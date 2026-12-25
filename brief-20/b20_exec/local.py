"""Backend ``local``: committed scripts only, for tests and replay. It is not a security boundary.

Linux only. It refuses a program of a model and any program that is not on the list of committed
scripts. Manifest, code and answer go to ``<scratch>/exec/<exec_id>/``, never into Git.
"""

from __future__ import annotations

import hashlib
import json
import os
import secrets
import sys
from pathlib import Path

from . import allowlist, canon, manifest, response_check

ROOT = Path(__file__).resolve().parents[1]
SANDBOX = ROOT / "sandbox"
SCRATCH = ROOT / ".scratch"


class LocalRefused(Exception):
    """Nothing was run and no manifest was written. ``code`` says why."""

    def __init__(self, code: str, message: str = ""):
        super().__init__(f"{code}: {message}" if message else code)
        self.code = code


def load_runner():
    """The module ``sandbox/runner.py``; in the Lambda package it lies at the root."""
    if str(SANDBOX) not in sys.path:
        sys.path.append(str(SANDBOX))
    import runner

    return runner


def _texts(tables) -> dict[str, str]:
    """``{name: CSV text}`` from a mapping (text, bytes or path) or from request entries."""
    if isinstance(tables, dict):
        items = tables.items()
    else:
        items = [(e["name"], e["csv"] if "csv" in e else Path(e["path"])) for e in tables]
    out = {}
    for name, value in items:
        if isinstance(value, os.PathLike):
            value = Path(value).read_bytes()
        out[name] = value.decode("utf-8") if isinstance(value, bytes) else value
        if name not in out or not isinstance(out[name], str):
            raise LocalRefused("bad_request", "a table is not text")
    return out


def _entry(name: str, text: str) -> dict:
    data = text.encode("utf-8")
    return {"name": name, "csv": text, "sha256": hashlib.sha256(data).hexdigest(),
            "bytes": len(data), "rows": max(data.count(b"\n") - 1, 0)}


def run_local(*, code, tables, contract, seeds, limits=None, question_id, table_set_id,
              relation="none", run_id, model_id=None, replay_result_sha256=None,
              relation_index=0, dictionary=None, scratch=None, listing=None) -> dict:
    """Run one committed script and return the answer in the shape of the analyst.

    ``limits`` may name only some limits; the others are the defaults. A relation other than
    ``none`` and ``replay`` needs the ``dictionary`` of the question. ``listing`` replaces the
    committed allowlist and ``scratch`` the output folder; both are for tests.
    """
    if model_id is not None:
        raise LocalRefused("model_program", "a program of a model never runs on the local backend")
    if not isinstance(code, str) or not allowlist.allows(code, listing=listing or allowlist.LIST):
        raise LocalRefused("not_listed", "the program is not on the list of committed scripts")
    runner = load_runner()
    if not runner.CONTRACT_FILE.is_file():
        raise LocalRefused("executor_contract_missing")
    executor_sha = hashlib.sha256(runner.CONTRACT_FILE.read_bytes()).hexdigest()
    contract_sha = canon.contract_sha256(contract)

    source = _texts(tables)
    delivered, run_code = source, code
    if relation not in ("none", "replay"):
        if dictionary is None:
            raise LocalRefused("relation_failed", "the relation needs the dictionary")
        from . import relations

        try:
            changed = relations.apply_relation(
                relation, tables=source, contract=contract, dictionary=dictionary,
                table_set_id=table_set_id, relation_index=relation_index, code=code)
        except relations.RelationError as error:
            raise LocalRefused("relation_failed", str(error)) from None
        delivered, run_code = changed["tables"], changed["code"] or code

    exec_id = secrets.token_hex(8)
    entries = [_entry(name, text) for name, text in sorted(delivered.items())]
    request = {
        "schema": runner.SCHEMA_REQUEST, "exec_id": exec_id, "question_id": question_id,
        "executor_contract_sha256": executor_sha, "code": run_code,
        "code_sha256": canon.sha256_hex(run_code), "tables": entries, "seeds": list(seeds),
        "limits": {**runner.DEFAULT_LIMITS, **(limits or {})},
    }
    answer = runner.run(request, profile="ci")
    own_keys = [os.environ.get(k) for k in ("AWS_SECRET_ACCESS_KEY", "AWS_SESSION_TOKEN")]
    for key in ("stdout", "result_vars", "run_log"):
        answer[key] = response_check.redact(answer[key], own_keys)

    replay_ok = None
    if relation == "replay" and replay_result_sha256 is not None:
        replay_ok = (answer["exit_status"] == "ok"
                     and canon.result_vars_sha256(answer["result_vars"]) == replay_result_sha256)
    record = None
    # A refusal of the runner for an input that no manifest can describe leaves no manifest.
    try:
        record = manifest.build(
            exec_id=exec_id, run_id=run_id, question_id=question_id, backend="local",
            package_sha256=None, python_version=answer["python_version"], model_id=None,
            prompt_sha256=None, contract_sha256=contract_sha, executor_contract_sha256=executor_sha,
            code_sha256=answer["code_sha256"],
            inputs=[{"name": e["name"], "table_set_id": table_set_id,
                     "source_sha256": canon.sha256_hex(source[e["name"]]), "sha256": e["sha256"],
                     "bytes": e["bytes"], "rows": e["rows"], "relation": relation}
                    for e in entries],
            seeds=seeds, duration_ms=answer["duration_ms"], peak_memory_mb=answer["peak_memory_mb"],
            exit_status=answer["exit_status"], stdout=answer["stdout"],
            stdout_truncated=answer["stdout_truncated"], result_vars=answer["result_vars"],
            run_log=answer["run_log"], replay_ok=replay_ok)
    except manifest.ManifestError:
        if answer["exit_status"] != "refused":
            raise

    response = {
        **answer, "manifest": record, "manifest_sha256": None, "contract_sha256": contract_sha,
        "replay_ok": replay_ok, "infra_error": None,
        "refusal_code": answer["exit_detail"] if answer["exit_status"] == "refused" else None,
    }
    if record is not None:
        data = manifest.manifest_bytes(record)
        response["manifest_sha256"] = canon.sha256_hex(data)
        folder = Path(scratch or SCRATCH) / "exec" / exec_id
        folder.mkdir(parents=True)
        (folder / "code.py").write_bytes(run_code.encode("utf-8"))
        (folder / "response.json").write_text(json.dumps(answer, sort_keys=True) + "\n",
                                              encoding="utf-8", newline="\n")
        (folder / "manifest.json").write_bytes(data)
    return response
