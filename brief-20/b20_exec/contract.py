"""Analysis contract: parsing, canonical form, hash and validation.

One implementation for the `local` backend, the analyst function and the agent loop.
Standard library only: the schema file is interpreted here (the keywords it uses, no more).
"""
from __future__ import annotations

import hashlib
import json
import math
import re
import unicodedata
from functools import lru_cache
from pathlib import Path

from . import canon

SCHEMA_PATH = Path(__file__).resolve().parent.parent / "contracts" / "analysis-contract-v1.schema.json"
MAX_ERRORS = 5


class ContractError(ValueError):
    """The contract cannot be used. `errors` holds items with `path`, `code`, `allowed`."""

    def __init__(self, errors):
        self.errors = list(errors)[:MAX_ERRORS]
        super().__init__(", ".join(f"{e['code']} at {e['path']}" for e in self.errors))


def _error(path, code, allowed=None):
    return {"path": path or "$", "code": code, "allowed": allowed}


@lru_cache(maxsize=1)
def load_schema() -> dict:
    return json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))


# --- parsing -----------------------------------------------------------------

def _no_duplicates(pairs):
    out = {}
    for key, value in pairs:
        if key in out:
            raise ContractError([_error("$", "not_allowed", "unique keys")])
        out[key] = value
    return out


def _no_constant(_):
    raise ContractError([_error("$", "not_allowed", "finite numbers")])


def parse(data: str | bytes) -> dict:
    """Parse JSON text; duplicate keys, NaN and infinity are errors."""
    try:
        if isinstance(data, bytes):
            data = data.decode("utf-8")
        value = json.loads(data, object_pairs_hook=_no_duplicates, parse_constant=_no_constant)
    except ContractError:
        raise
    except (ValueError, RecursionError) as exc:
        raise ContractError([_error("$", "wrong_type", "object")]) from exc
    if not isinstance(value, dict):
        raise ContractError([_error("$", "wrong_type", "object")])
    return value


# --- schema ------------------------------------------------------------------

def _is_type(value, name):
    if name == "null":
        return value is None
    if name == "boolean":
        return isinstance(value, bool)
    if name == "object":
        return isinstance(value, dict)
    if name == "array":
        return isinstance(value, list)
    if name == "string":
        return isinstance(value, str)
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    if isinstance(value, float) and not math.isfinite(value):
        return False
    return name == "number" or value == int(value)


def _same(a, b):
    return isinstance(a, bool) == isinstance(b, bool) and a == b


def _join(path, key):
    return f"{path}.{key}" if path else key


def _walk(value, schema, root, path, out):
    """Append the errors of `value` against `schema` to `out`."""
    if "$ref" in schema:
        _walk(value, root["$defs"][schema["$ref"].rsplit("/", 1)[1]], root, path, out)
    types = schema.get("type")
    if types is not None:
        types = [types] if isinstance(types, str) else types
        if not any(_is_type(value, t) for t in types):
            out.append(_error(path, "wrong_type", types))
            return
    if "const" in schema and not _same(value, schema["const"]):
        out.append(_error(path, "not_allowed", [schema["const"]]))
    if "enum" in schema and not any(_same(value, v) for v in schema["enum"]):
        out.append(_error(path, "not_allowed", schema["enum"]))
    if isinstance(value, str):
        if "pattern" in schema and not re.fullmatch(schema["pattern"].strip("^$"), value):
            out.append(_error(path, "not_allowed", schema["pattern"]))
        _limits(len(value), schema, "minLength", "maxLength", path, out)
    elif _is_type(value, "number"):
        _limits(value, schema, "minimum", "maximum", path, out)
    elif isinstance(value, list):
        _limits(len(value), schema, "minItems", "maxItems", path, out)
        if schema.get("uniqueItems") and len({json.dumps(v, sort_keys=True) for v in value}) != len(value):
            out.append(_error(path, "not_allowed", "unique items"))
        if "items" in schema:
            for i, item in enumerate(value[:1001]):
                _walk(item, schema["items"], root, f"{path}[{i}]", out)
    elif isinstance(value, dict):
        for key in schema.get("required", ()):
            if key not in value:
                out.append(_error(_join(path, key), "missing_field"))
        known = schema.get("properties", {})
        if schema.get("additionalProperties") is False and any(k not in known for k in value):
            # The unknown name came from the caller, so it is not repeated.
            out.append(_error(path, "unknown_field", sorted(known)))
        for key, sub in known.items():
            if key in value:
                _walk(value[key], sub, root, _join(path, key), out)
    for branch in schema.get("allOf", ()):
        if "if" not in branch:
            _walk(value, branch, root, path, out)
            continue
        probe = []
        _walk(value, branch["if"], root, path, probe)
        if probe:
            continue
        found = []
        _walk(value, branch.get("then", {}), root, path, found)
        if branch.get("$comment", "").startswith("X"):
            found = [dict(e, code=branch["$comment"]) for e in found]
        out.extend(found)


def _limits(size, schema, low, high, path, out):
    if (low in schema and size < schema[low]) or (high in schema and size > schema[high]):
        out.append(_error(path, "out_of_range", {k: schema[k] for k in (low, high) if k in schema}))


# --- canonical form ----------------------------------------------------------

def _normalise(value, depth=0):
    if depth > 8:
        raise ContractError([_error("$", "not_allowed", "nesting of the schema")])
    if value is None or isinstance(value, bool):
        return value
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        if not math.isfinite(value):
            raise ContractError([_error("$", "not_allowed", "finite numbers")])
        if not value.is_integer():
            value = round(value, 6)
        return int(value) if value.is_integer() else value
    if isinstance(value, str):
        return unicodedata.normalize("NFC", value)
    if isinstance(value, list):
        return [_normalise(v, depth + 1) for v in value]
    if isinstance(value, dict) and all(isinstance(k, str) for k in value):
        return {unicodedata.normalize("NFC", k): _normalise(v, depth + 1) for k, v in value.items()}
    raise ContractError([_error("$", "wrong_type", "JSON value")])


def _as_set(items):
    if not isinstance(items, list):
        return items
    unique = {canon.canonical_bytes(v): v for v in items}
    return [unique[k] for k in sorted(unique)]


def canonical_bytes(contract: dict) -> bytes:
    """Canonical JSON of a contract: the bytes that are hashed and stored.

    Rejects unknown fields and non-finite numbers. It does not check anything else; see `validate`.
    """
    if not isinstance(contract, dict):
        raise ContractError([_error("$", "wrong_type", "object")])
    value = _normalise(contract)
    found = []
    _walk(value, load_schema(), load_schema(), "", found)
    unknown = [e for e in found if e["code"] == "unknown_field"]
    if unknown:
        raise ContractError(unknown)
    for key in ("tables", "unit_of_analysis", "outcome", "adjust_for"):
        if key in value:
            value[key] = _as_set(value[key])
    population = value.get("population")
    if isinstance(population, dict):
        for item in population.get("include") if isinstance(population.get("include"), list) else []:
            if isinstance(item, dict) and item.get("op") == "in":
                item["value"] = _as_set(item.get("value"))
        for key in ("include", "dedupe_by"):
            if key in population:
                population[key] = _as_set(population[key])
    if isinstance(value.get("sentinels"), list):
        for item in value["sentinels"]:
            if isinstance(item, dict) and "values" in item:
                item["values"] = _as_set(item["values"])
        value["sentinels"] = _as_set(value["sentinels"])
    return canon.canonical_bytes(value)


def contract_sha256(contract: dict) -> str:
    return hashlib.sha256(canonical_bytes(contract)).hexdigest()


# --- validation --------------------------------------------------------------

def column_refs(contract: dict):
    """(path, "table.column") for every column a structurally valid contract names."""
    population = contract["population"]
    for i, item in enumerate(population["include"]):
        yield f"population.include[{i}].column", item["column"]
    for i, column in enumerate(population["dedupe_by"]):
        yield f"population.dedupe_by[{i}]", column
    for key in ("unit_of_analysis", "outcome", "adjust_for"):
        for i, column in enumerate(contract[key]):
            yield f"{key}[{i}]", column
    if contract["cluster"] is not None:
        yield "cluster", contract["cluster"]
    if contract["groups"] is not None:
        yield "groups.column", contract["groups"]["column"]
    if contract["censoring"] is not None:
        yield "censoring.flag", contract["censoring"]["flag"]
    for i, item in enumerate(contract["sentinels"]):
        yield f"sentinels[{i}].column", item["column"]


def validate(contract: dict, dictionary: dict | None = None, seeds: list | None = None) -> list[dict]:
    """Errors of a contract, at most five; an empty list means it is usable.

    A wrong but understandable analysis passes: missing clusters, sentinels or adjustments are
    findings of the verification layer, not of this check.
    `dictionary` is the public dictionary of the question (rule X8), `seeds` the request's (X7).
    """
    out: list[dict] = []
    schema = load_schema()
    _walk(contract, schema, schema, "", out)
    if any(not e["code"].startswith("X") for e in out):
        return out[:MAX_ERRORS]
    tables = contract["tables"]
    if contract["population"]["table"] not in tables:
        out.append(_error("population.table", "X1", "a table listed in tables"))
    refs = list(column_refs(contract))
    for path, column in refs:
        if column.split(".")[0] not in tables:
            out.append(_error(path, "X1", "a column of a table listed in tables"))
    groups = contract["groups"]
    if groups is not None and _same(_normalise(groups["compare"]), _normalise(groups["reference"])):
        out.append(_error("groups.compare", "X5", "a value different from groups.reference"))
    if seeds is not None and _normalise(list(contract["seeds"])) != _normalise(list(seeds)):
        out.append(_error("seeds", "X7", "the seeds of the request"))
    if dictionary is not None:
        columns = {t["name"]: {c["name"] for c in t["columns"]} for t in dictionary["tables"]}
        for i, name in enumerate(tables):
            if name not in columns:
                out.append(_error(f"tables[{i}]", "unknown_table"))
        for path, column in refs:
            table, name = column.split(".")
            if table in tables and table in columns and name not in columns[table]:
                out.append(_error(path, "unknown_column"))
    return out[:MAX_ERRORS]


def check(contract: dict, dictionary: dict | None = None, seeds: list | None = None) -> bytes:
    """Validate and return the canonical bytes; raise `ContractError` otherwise."""
    errors = validate(contract, dictionary, seeds)
    if errors:
        raise ContractError(errors)
    return canonical_bytes(contract)
