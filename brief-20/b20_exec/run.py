"""Demo: run a committed script of one question on ``local`` or ``lambda``.

    python -m b20_exec.run --backend local --question <task_id> --script reference

``--relation`` runs the script on the tables as ``b20_exec/relations.py`` changes them.
``--relation replay`` runs it twice; the second request carries ``replay_of``. ``--invalid-contract``
(``lambda`` only) sends a contract that the analyst has to refuse.

The family of the question and the script are looked up here, at the caller; they are not part of
the request. Exit codes: 0 fine, 1 the program did not end ``ok``, 2 bad arguments, 3 refused,
4 AWS or infrastructure failure, 5 the manifest does not pass its schema, 6 ``result_vars``
differ from ``--expect``, or from the first run of a replay, or the invalid contract was not refused.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import statistics
import sys
import time
from pathlib import Path

from b20_exec import canon, relations
from b20_grade.backend import (BRIEF, BackendError, LambdaRunner, LocalRunner, analyst_request,
                               mask, new_run_id)

OK, NOT_OK, USAGE, REFUSED, INFRA, BAD_MANIFEST, DIFFERS = range(7)
SET = BRIEF / "fixtures" / "labsim" / "v1" / "analysis-v1"
SCHEMA = BRIEF / "contracts" / "sandbox-run-v1.schema.json"
MAX_REPEAT = 20


class Usage(Exception):
    pass


def load_question(set_folder: Path, traps: Path, question: str, script: str) -> dict:
    """Code, contract, tables and table set of one question."""
    if not re.fullmatch(r"[0-9a-f]{16}", question):
        raise Usage("--question must be 16 hex characters")
    try:
        lines = (set_folder / "tasks.ndjson").read_text(encoding="utf-8").splitlines()
        task = next(t for t in map(json.loads, lines) if t["task_id"] == question)
        dgp = json.loads((set_folder / "dgp.yaml").read_text(encoding="utf-8"))
        truth = next(t for t in dgp["tasks"] if t["task_id"] == question)
    except (OSError, StopIteration):
        raise Usage("the question is not in this set") from None
    folder = traps / truth["family"]
    variant = truth.get("params", {}).get("variant")
    stems = ["contract_naive"] if script == "naive" else []  # as b20_traps.family.contract_for
    contract = next((path for stem in stems + ["contract"]
                     for path in (folder / f"{stem}.{variant}.json", folder / f"{stem}.json")
                     if path.is_file()), folder / "contract.json")
    tables = {}
    for entry in task["tables"]:
        data = (set_folder / entry["path"]).read_bytes()
        if hashlib.sha256(data).hexdigest() != entry["sha256"]:
            raise Usage("a table of the set differs from its hash")
        tables[entry["name"]] = data.decode("utf-8")
    return {"code": (folder / f"{script}.py").read_bytes().decode("utf-8"),
            "contract": json.loads(contract.read_text(encoding="utf-8")),
            "tables": tables,
            "dictionary": task.get("dictionary") or {},
            "table_set_id": Path(task["tables"][0]["path"]).parts[1]}


def manifest_of(response: dict, scratch: Path) -> dict | None:
    if isinstance(response.get("manifest"), dict):
        return response["manifest"]
    exec_id = response.get("exec_id")
    if exec_id and re.fullmatch(r"[0-9a-f]{16}", exec_id):
        path = scratch / "exec" / exec_id / "manifest.json"
        if path.is_file():
            return json.loads(path.read_text(encoding="utf-8"))
    return None


def manifest_errors(manifest: dict | None, schema: Path) -> list[str]:
    if manifest is None:
        return ["no manifest"]
    import jsonschema

    validator = jsonschema.Draft202012Validator(json.loads(schema.read_text(encoding="utf-8")))
    return [f"{e.json_path}: {e.validator}" for e in validator.iter_errors(manifest)]


def _execute(args, question, runner, run_local=None, relation="none", replay_of=None) -> dict:
    if args.backend == "lambda":
        contract = question["contract"]
        if args.invalid_contract:  # canonical and hashed as any other, but outside the schema
            contract = {**contract, "operation": "not_an_operation"}
        request = analyst_request(
            run_id=args.run_id, question_id=args.question, table_set_id=question["table_set_id"],
            code=question["code"], contract=contract)
        request["relation"] = relation
        if replay_of is not None:
            request["replay_of"] = replay_of
        return runner.invoke(request)
    if relation != "none":
        def changed(**request):
            target = run_local
            if target is None:
                from b20_exec.local import run_local as target  # needs Linux
            request.update(relation=relation, dictionary=question["dictionary"])
            if replay_of is not None:
                request["replay_result_sha256"] = replay_of["result_vars_sha256"]
            return target(**request)

        runner = LocalRunner(run_local=changed, run_id=args.run_id)
    return runner(question["code"], question["tables"], question["contract"], args.question,
                  question["table_set_id"])


def _stopped(response: dict) -> int | None:
    """The exit code of an answer that holds no run."""
    if response.get("infra_error"):
        print(mask(f"infra_error: {response['infra_error']}"), file=sys.stderr)
        return INFRA
    if response.get("exit_status") == "refused":
        print(mask(f"refused: {response.get('refusal_code')}"), file=sys.stderr)
        return REFUSED
    return None


def _write_timing(path: Path, args, durations: list) -> None:
    summary = {
        key: {"median": statistics.median(values), "max": max(values)}
        for key in ("duration_ms", "caller_ms")
        if (values := [d[key] for d in durations if d[key] is not None])
    }
    record = {"backend": args.backend, "question_id": args.question, "script": args.script,
              "runs": durations, "summary": summary}
    path.parent.mkdir(parents=True, exist_ok=True)
    old = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else []
    path.write_bytes((json.dumps(old + [record], indent=2, sort_keys=True) + "\n").encode())


def main(argv=None, *, runner=None, set_folder=SET, traps=BRIEF / "traps", schema=SCHEMA,
         scratch=BRIEF / ".scratch", run_local=None) -> int:
    parser = argparse.ArgumentParser(prog="python -m b20_exec.run", description="Sandbox demo")
    parser.add_argument("--backend", choices=("local", "lambda"), required=True)
    parser.add_argument("--question", required=True)
    parser.add_argument("--script", choices=("reference", "naive"), required=True)
    parser.add_argument("--relation", default="none", choices=relations.RELATIONS)
    parser.add_argument("--invalid-contract", action="store_true")
    parser.add_argument("--expect", help="SHA-256 of result_vars of the other backend")
    parser.add_argument("--repeat", type=int, default=1)
    parser.add_argument("--timing", type=Path)
    parser.add_argument("--set", dest="set_folder", type=Path, default=Path(set_folder))
    try:
        args = parser.parse_args(argv)
    except SystemExit as stop:
        return OK if stop.code == 0 else USAGE
    try:
        if not 1 <= args.repeat <= MAX_REPEAT:
            raise Usage(f"--repeat must be 1 to {MAX_REPEAT}")
        if args.expect and not re.fullmatch(r"[0-9a-f]{64}", args.expect):
            raise Usage("--expect must be 64 hex characters")
        if args.invalid_contract and (args.backend != "lambda" or args.relation != "none"):
            raise Usage("--invalid-contract needs --backend lambda and no --relation")
        if args.repeat != 1 and (args.invalid_contract or args.relation == "replay"):
            raise Usage("--repeat does not go with replay or --invalid-contract")
        question = load_question(args.set_folder, traps, args.question, args.script)
        args.run_id = new_run_id()
        if runner is None:
            runner = LocalRunner(run_id=args.run_id) if args.backend == "local" else LambdaRunner()

        durations, shown, replay_of = [], None, None
        if args.relation == "replay":
            first = _execute(args, question, runner, run_local)
            if (code := _stopped(first)) is not None:
                return code
            if first.get("exit_status") != "ok":
                print(f"the first run of the replay: {first.get('exit_status')}", file=sys.stderr)
                return NOT_OK
            replay_of = {"exec_id": first["exec_id"],
                         "result_vars_sha256": canon.result_vars_sha256(first["result_vars"])}
            print(f"first run: ev:exec:{first['exec_id']}")
        for _ in range(args.repeat):
            started = time.monotonic()
            response = _execute(args, question, runner, run_local, args.relation, replay_of)
            caller_ms = round((time.monotonic() - started) * 1000)
            status = response.get("exit_status")
            if (code := _stopped(response)) is not None:
                return code
            if args.invalid_contract:
                print("the invalid contract was not refused", file=sys.stderr)
                return DIFFERS
            manifest = manifest_of(response, scratch)
            durations.append({"duration_ms": (manifest or {}).get("duration_ms"),
                              "caller_ms": caller_ms, "exit_status": status})
            digest = (canon.result_vars_sha256(response["result_vars"])
                      if response.get("result_vars") is not None else None)
            if shown is None:
                shown = (response, manifest, digest)
            elif digest != shown[2]:
                print("result_vars differ between repetitions", file=sys.stderr)
                return DIFFERS

        response, manifest, digest = shown
        if response.get("result_vars") is not None:
            print("result_vars: " + canon.canonical_bytes(response["result_vars"]).decode().strip())
            print(f"result_vars_sha256: {digest}")
        print(f"evidence: ev:exec:{response.get('exec_id')}")
        print("manifest: " + mask(json.dumps(manifest, sort_keys=True)))
        print(f"exit_status: {response.get('exit_status')}")
        if response.get("relation_info") is not None:
            print("relation_info: " + mask(json.dumps(response["relation_info"], sort_keys=True)))
        if replay_of is not None:
            print(f"replay_ok: {json.dumps(response.get('replay_ok'))}")
        if args.timing:
            _write_timing(args.timing, args, durations)
        errors = manifest_errors(manifest, schema)
        if errors:
            print(mask("manifest does not pass sandbox-run/v1: " + "; ".join(errors[:5])),
                  file=sys.stderr)
            return BAD_MANIFEST
        if any(d["exit_status"] != "ok" for d in durations):
            return NOT_OK
        if replay_of is not None and response.get("replay_ok") is not True:
            print("the replay gave other result_vars", file=sys.stderr)
            return DIFFERS
        if args.expect and digest != args.expect:
            print("result_vars differ from --expect", file=sys.stderr)
            return DIFFERS
        return OK
    except Usage as error:
        print(f"error: {error}", file=sys.stderr)
        return USAGE
    except Exception as error:  # LocalRefused: its module is not imported on the lambda path
        if type(error).__name__ == "LocalRefused":
            print(mask(f"refused: {error.code}"), file=sys.stderr)
            return REFUSED
        if not isinstance(error, BackendError):
            raise
        print(f"AWS: {error}", file=sys.stderr)
        return INFRA


if __name__ == "__main__":
    sys.exit(main())
