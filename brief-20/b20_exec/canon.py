"""Canonical forms and hashes of ``result_vars``, ``run_log`` and JSON documents. Standard library only.

The canonical form is JSON with sorted keys, the separators ``,`` and ``:``, ASCII only, no NaN and one
LF at the end. Numbers are rounded to 6 decimal places, ``-0.0`` is ``0`` and a whole value has no
decimal part, so 3 and 3.0 have one hash. The hash is the SHA-256 of those bytes.

The same file is used by the sandbox, the analyst, the ``local`` backend and the callers.
"""

from __future__ import annotations

import hashlib
import json
import math
import re

DECIMALS = 6
MAX_SAFE_INTEGER = 2 ** 53
MAX_RESULT_ITEMS = 50
MAX_STRING = 200
MAX_LOG_ITEMS = 1000
NAME_RE = re.compile(r"[a-z][a-z0-9_]{0,63}\Z")
RUN_LOG_SCHEMA = "b20-run-log/v1"
RUN_LOG_LISTS = ("tables_read", "drops", "joins", "tests", "fits", "corrections", "looks")
RUN_LOG_TOTALS = ("tests", "pvalues", "fits", "looks", "rows_dropped")


class CanonError(ValueError):
    """A value that has no canonical form, or breaks the rules of ``result_vars`` or ``run_log``."""


def _scalar(value):
    """A numpy scalar (or 0-d array) as the Python type; everything else unchanged."""
    if type(value).__module__.split(".")[0] == "numpy" and getattr(value, "ndim", None) == 0:
        return value.item()
    return value


def normalize(value, _depth=0):
    """The value with rounded numbers and plain Python types."""
    value = _scalar(value)
    if value is None or isinstance(value, bool):
        return value
    if isinstance(value, int):
        return int(value)
    if isinstance(value, float):
        if not math.isfinite(value):
            raise CanonError("NaN and infinity are not allowed")
        rounded = round(float(value), DECIMALS)
        return int(rounded) if rounded.is_integer() else rounded
    if isinstance(value, str):
        return str(value)
    if _depth > 20:
        raise CanonError("nested too deeply")
    if isinstance(value, dict):
        if not all(isinstance(key, str) for key in value):
            raise CanonError("keys must be strings")
        return {str(key): normalize(item, _depth + 1) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [normalize(item, _depth + 1) for item in value]
    raise CanonError(f"type {type(value).__name__} is not allowed")


def canonical_bytes(value) -> bytes:
    text = json.dumps(normalize(value), sort_keys=True, separators=(",", ":"), ensure_ascii=True,
                      allow_nan=False)
    return (text + "\n").encode("ascii")


def sha256_hex(data) -> str:
    if isinstance(data, str):
        data = data.encode("utf-8")
    return hashlib.sha256(data).hexdigest()


def sha256_value(value) -> str:
    return sha256_hex(canonical_bytes(value))


def _plain(value):
    """A scalar of ``result_vars`` or of a ``run_log`` entry."""
    value = normalize(value)
    if isinstance(value, str):
        if len(value) > MAX_STRING:
            raise CanonError(f"a string is longer than {MAX_STRING} characters")
    elif isinstance(value, int) and not isinstance(value, bool) and abs(value) > MAX_SAFE_INTEGER:
        raise CanonError("an integer is above 2^53")
    return value


def result_vars(value) -> dict:
    """Check the rules of ``result_vars`` and return the rounded copy."""
    if not isinstance(value, dict):
        raise CanonError("result_vars must be an object")
    if len(value) > MAX_RESULT_ITEMS:
        raise CanonError(f"more than {MAX_RESULT_ITEMS} entries")
    out = {}
    for name, item in value.items():
        if not isinstance(name, str) or not NAME_RE.match(name):
            raise CanonError("a name of result_vars does not match ^[a-z][a-z0-9_]{0,63}$")
        item = _plain(item)
        if not isinstance(item, (bool, int, float, str)):
            raise CanonError("result_vars is flat: numbers, booleans and strings only")
        out[name] = item
    return out


def result_vars_sha256(value) -> str:
    return sha256_value(result_vars(value))


def run_log(value) -> dict:
    """Check the shape of a run log and return the rounded copy."""
    if not isinstance(value, dict) or value.get("schema") != RUN_LOG_SCHEMA:
        raise CanonError("not a run log")
    known = {"schema", "totals", "truncated", "imports_outside_list", "environment", *RUN_LOG_LISTS}
    if set(value) != known:
        raise CanonError("the run log has missing or unknown fields")
    for key in RUN_LOG_LISTS:
        items = value[key]
        if not isinstance(items, list) or len(items) > MAX_LOG_ITEMS:
            raise CanonError(f"run_log.{key} is not a list of at most {MAX_LOG_ITEMS} items")
        for item in items:
            if not isinstance(item, dict):
                raise CanonError(f"run_log.{key} holds something that is not an object")
            for field in item.values():
                if isinstance(field, list):
                    for entry in field:
                        _plain(entry)
                elif field is not None:
                    _plain(field)
    totals = value["totals"]
    if not isinstance(totals, dict) or set(totals) != set(RUN_LOG_TOTALS) or not all(
            type(n) is int and 0 <= n <= MAX_SAFE_INTEGER for n in totals.values()):
        raise CanonError("run_log.totals is wrong")
    if not isinstance(value["truncated"], bool):
        raise CanonError("run_log.truncated is not a boolean")
    imports = value["imports_outside_list"]
    if not isinstance(imports, list) or not all(isinstance(name, str) for name in imports):
        raise CanonError("run_log.imports_outside_list is wrong")
    if not isinstance(value["environment"], dict):
        raise CanonError("run_log.environment is wrong")
    return normalize(value)


def contract_sha256(contract) -> str:
    """Hash of an analysis contract, in the canonical form of ``b20_exec.contract`` when it exists."""
    try:
        from b20_exec.contract import canonical_bytes as of_contract
    except ImportError:
        return sha256_value(contract)
    return sha256_hex(of_contract(contract))
