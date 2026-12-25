"""Handler of ``rl-ds-analyst``, the only caller of the sandbox. It calls no model.

One request is one execution (executor contract, sections 8 and 9), in this order:

1. switch ``true``;  2. shape of the request;  3. hash of the executor contract;
4. hash of the analysis contract;  5. the contract passes its schema and names tables of the
question;  6. ``exec_id`` and ``contract.json``;  7. only now the tables, against ``SHA256SUMS``;
8. the relation;  9. the event of the sandbox (five fields, nothing about the question);
10. one synchronous invocation;  11. check and redact the answer;  12. ``code.py``,
``response.json``, ``manifest.json``;  13. answer the caller. A table is never returned.

``refusal_code`` says why nothing was run. ``infra_error`` says that the failure is not one of the
program, so the caller does not count the attempt.

The AWS clients are parameters. ``boto3`` is imported only in ``_live``.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import secrets
import sys
import time
from pathlib import Path

from . import canon, contract as contracts, manifest, relations, response_check
from .table_store import TableError, TableStore

PACKAGE = Path(__file__).resolve().parents[1]
SET_FOLDERS = ("frozen", "fresh", "dev", "drills")
SWITCH_CACHE_S = 10
MAX_EVENT_BYTES = 5_500_000
MAX_SEEDS = 20
MAX_RELATION_INDEX = 99
THROTTLE_REPEATS = 2
THROTTLE_WAIT_S = 2
MIN_REMAINING_MS = 70_000
SANDBOX_READ_TIMEOUT_S = 65

ID16 = re.compile(r"[0-9a-f]{16}\Z")
SHA256 = re.compile(r"[0-9a-f]{64}\Z")
RUN_ID = re.compile(r"b20-[0-9]{8}T[0-9]{6}Z-[0-9a-f]{8}\Z")
MODEL_ID = re.compile(r"[a-z][a-z0-9.:-]{0,127}\Z")
REQUIRED = {"run_id", "question_id", "table_set_id", "code", "contract", "contract_sha256",
            "executor_contract_sha256", "seeds", "limits", "model_id", "prompt_sha256"}
OPTIONAL = {"relation", "relation_index", "replay_of"}
ANSWER_FIELDS = ("exec_id", "code_sha256", "contract_sha256", "exit_status", "exit_detail",
                 "result_vars", "run_log", "stdout", "stdout_truncated", "duration_ms",
                 "peak_memory_mb", "python_version", "leftover_processes", "replay_ok", "manifest",
                 "manifest_sha256", "refusal_code", "infra_error", "relation_info")


def _runner():
    """Only for the caps of the limits and the path of the executor contract; nothing runs here."""
    try:
        import runner
    except ImportError:
        sys.path.append(str(PACKAGE / "sandbox"))
        import runner
    return runner


class _Refused(Exception):
    pass


def _check(condition, code: str = "bad_request") -> None:
    if not condition:
        raise _Refused(code)


def _matches(pattern, value) -> bool:
    return isinstance(value, str) and pattern.match(value) is not None


def _error_code(error: Exception) -> str:
    """The code of a botocore error, or the class name. Never the text: it can hold an ARN."""
    response = getattr(error, "response", None)
    if isinstance(response, dict):
        code = (response.get("Error") or {}).get("Code")
        if code:
            return str(code)
    return type(error).__name__


def _answer(**fields) -> dict:
    out = dict.fromkeys(ANSWER_FIELDS)
    out.update(exit_status="refused", stdout="", stdout_truncated=False, duration_ms=0,
               leftover_processes=0)
    out.update(fields)
    return out


class Analyst:
    """``ssm``, ``lambda_client`` and ``s3`` are boto3 clients or stand-ins with the same calls.

    The sandbox client must have automatic retries off: a retry would run the program again.
    """

    def __init__(self, *, ssm, lambda_client, s3, switch_param, sandbox_function, runs_bucket,
                 sandbox_package_sha256, package_dir=PACKAGE / "sets", clock=time.monotonic,
                 sleep=time.sleep, new_id=lambda: secrets.token_hex(8), log=print):
        self.ssm, self.lambda_client, self.s3 = ssm, lambda_client, s3
        self.switch_param, self.sandbox_function = switch_param, sandbox_function
        self.runs_bucket, self.package_sha256 = runs_bucket, sandbox_package_sha256
        self.clock, self.sleep, self.new_id, self.log = clock, sleep, new_id, log
        self._switch_read = None  # (time, value) of the last successful read
        runner = _runner()
        self.caps = dict(runner.CAPS)
        self.max_csv = runner.MAX_CSV_BYTES
        self.executor_sha = hashlib.sha256(runner.CONTRACT_FILE.read_bytes()).hexdigest()
        folders = [Path(package_dir) / name for name in SET_FOLDERS]
        folders = [f for f in folders if (f / "SHA256SUMS").is_file()]
        self.store = TableStore(*folders)
        self.dictionaries = {}
        for folder in folders:
            path = folder / "tasks.ndjson"
            if path.is_file():
                for line in path.read_text(encoding="utf-8").splitlines():
                    if line:
                        row = json.loads(line)
                        self.dictionaries[row["task_id"]] = row.get("dictionary") or {}

    # Steps 1 to 5: no table is read here.

    def _switched_on(self) -> bool:
        now = self.clock()
        if self._switch_read is None or now - self._switch_read[0] >= SWITCH_CACHE_S:
            self._switch_read = None
            try:
                value = self.ssm.get_parameter(Name=self.switch_param)["Parameter"]["Value"]
            except Exception as error:  # unreadable means off, and it is not cached
                self.log(f"switch unreadable: {_error_code(error)}")
                return False
            self._switch_read = (now, value)
        return self._switch_read[1] == "true"

    def _shape(self, request) -> dict:
        _check(isinstance(request, dict) and REQUIRED <= set(request) <= REQUIRED | OPTIONAL)
        r = {"relation": "none", "relation_index": 0, "replay_of": None, **request}
        _check(_matches(RUN_ID, r["run_id"]))
        _check(_matches(ID16, r["question_id"]) and _matches(ID16, r["table_set_id"]))
        _check(isinstance(r["code"], str) and "\r" not in r["code"])
        try:
            size = len(r["code"].encode("utf-8"))
        except UnicodeEncodeError:
            raise _Refused("bad_request") from None
        _check(0 < size <= 65536)
        _check(isinstance(r["contract"], dict))
        _check(_matches(SHA256, r["contract_sha256"]))
        _check(_matches(SHA256, r["executor_contract_sha256"]))
        _check(isinstance(r["seeds"], list) and len(r["seeds"]) <= MAX_SEEDS
               and all(type(s) is int and 0 <= s < 2 ** 64 for s in r["seeds"]))
        limits = r["limits"]
        _check(isinstance(limits, dict) and set(limits) <= set(self.caps))
        for name, value in limits.items():
            kinds = (int, float) if name == "wall_s" else (int,)
            _check(type(value) in kinds and 0 < value <= self.caps[name])
        r["limits"] = {**self.caps, **limits}
        _check((r["model_id"] is None) == (r["prompt_sha256"] is None))
        _check(r["model_id"] is None or _matches(MODEL_ID, r["model_id"])
               and _matches(SHA256, r["prompt_sha256"]))
        _check(isinstance(r["relation"], str) and r["relation"] in relations.RELATIONS)
        _check(type(r["relation_index"]) is int and 0 <= r["relation_index"] <= MAX_RELATION_INDEX)
        replay = r["replay_of"]
        if replay is not None:
            _check(r["relation"] == "replay" and isinstance(replay, dict)
                   and set(replay) == {"exec_id", "result_vars_sha256"}
                   and _matches(ID16, replay["exec_id"])
                   and _matches(SHA256, replay["result_vars_sha256"]))
        return r

    def _admit(self, request) -> tuple[dict, bytes]:
        r = self._shape(request)
        _check(r["executor_contract_sha256"] == self.executor_sha, "executor_contract_mismatch")
        try:
            stored = contracts.canonical_bytes(r["contract"])
        except (contracts.ContractError, RecursionError, UnicodeError):
            raise _Refused("contract_invalid") from None
        _check(hashlib.sha256(stored).hexdigest() == r["contract_sha256"], "contract_mismatch")
        _check(not contracts.validate(r["contract"]), "contract_invalid")
        dictionary = self.dictionaries.get(r["question_id"])
        _check(dictionary is not None, "table_mismatch")
        known = {t["name"] for t in dictionary.get("tables", [])}
        _check(not known or set(r["contract"]["tables"]) <= known, "contract_invalid")
        return r, stored

    # Steps 6 to 13

    def _put(self, exec_id: str, name: str, body: bytes) -> bool:
        try:
            self.s3.put_object(Bucket=self.runs_bucket, Key=f"exec/{exec_id}/{name}", Body=body,
                               IfNoneMatch="*")
        except Exception as error:
            self.log(f"{exec_id}: {name} not written: {_error_code(error)}")
            return False
        return True

    def handle(self, request, remaining_ms=None) -> dict:
        """``remaining_ms`` returns the time left of this invocation, as the Lambda context does."""
        if not self._switched_on():
            return _answer(refusal_code="switch_off")
        try:
            r, stored_contract = self._admit(request)
        except _Refused as refused:
            return _answer(refusal_code=str(refused))

        exec_id = self.new_id()
        answer = _answer(exec_id=exec_id, contract_sha256=r["contract_sha256"],
                         code_sha256=canon.sha256_hex(r["code"]),
                         python_version=".".join(map(str, sys.version_info[:3])))
        if not self._put(exec_id, "contract.json", stored_contract):
            answer.update(refusal_code="evidence_write_failed",
                          infra_error="evidence_write_failed")
            return answer
        self.log(f"{exec_id}: contract {r['contract_sha256']}")

        code, inputs, entries = r["code"], [], []
        try:
            try:
                source = self.store.load(r["question_id"], r["table_set_id"],
                                         r["contract"]["tables"])
            except TableError:
                raise _Refused("table_mismatch") from None
            delivered = source
            if r["relation"] not in ("none", "replay"):
                try:
                    changed = relations.apply_relation(
                        r["relation"], tables=source, contract=r["contract"],
                        dictionary=self.dictionaries[r["question_id"]],
                        table_set_id=r["table_set_id"], relation_index=r["relation_index"],
                        code=code)
                except Exception as error:  # it reads a program and a contract of a model
                    self.log(f"{exec_id}: relation failed: {type(error).__name__}")
                    raise _Refused("relation_failed") from None
                delivered, code = changed["tables"], changed["code"] or code
                answer["relation_info"] = changed["info"]
                answer["code_sha256"] = canon.sha256_hex(code)
            for name, text in sorted(delivered.items()):
                data = text.encode("utf-8")
                entry = {"name": name, "csv": text, "sha256": hashlib.sha256(data).hexdigest(),
                         "bytes": len(data), "rows": max(data.count(b"\n") - 1, 0)}
                entries.append(entry)
                inputs.append({"name": name, "table_set_id": r["table_set_id"],
                               "source_sha256": canon.sha256_hex(source[name]),
                               "sha256": entry["sha256"], "bytes": entry["bytes"],
                               "rows": entry["rows"], "relation": r["relation"]})
            event = json.dumps({"exec_id": exec_id, "code": code, "tables": entries,
                                "seeds": r["seeds"], "limits": r["limits"]}).encode("utf-8")
            _check(sum(e["bytes"] for e in entries) <= self.max_csv
                   and len(event) <= MAX_EVENT_BYTES, "payload_too_large")
        except _Refused as refused:
            answer["refusal_code"] = str(refused)
        else:
            self._invoke(event, answer, remaining_ms)

        if r["replay_of"] is not None and answer["refusal_code"] is None:
            answer["replay_ok"] = (
                answer["exit_status"] == "ok"
                and canon.result_vars_sha256(answer["result_vars"])
                == r["replay_of"]["result_vars_sha256"])
        return self._record(r, code, inputs, answer)

    def _invoke(self, event: bytes, answer: dict, remaining_ms) -> None:
        """Fill ``answer`` from one run of the sandbox."""
        exec_id = answer["exec_id"]
        repeats = 0
        while True:
            started = self.clock()
            try:
                reply = self.lambda_client.invoke(
                    FunctionName=self.sandbox_function, InvocationType="RequestResponse",
                    Payload=event)
                raw = reply["Payload"].read(response_check.MAX_RESPONSE_BYTES + 1)
                break
            except Exception as error:
                code = _error_code(error)
                # 429: the program did not run, so this is the only case that may be sent again.
                if (code == "TooManyRequestsException" and repeats < THROTTLE_REPEATS
                        and (remaining_ms is None or remaining_ms() > MIN_REMAINING_MS)):
                    repeats += 1
                    self.sleep(THROTTLE_WAIT_S)
                    continue
                self.log(f"{exec_id}: invoke failed: {code}")
                infra = {"TooManyRequestsException": "sandbox_throttled",
                         "ReadTimeoutError": "sandbox_no_reply",
                         "AccessDeniedException": "sandbox_denied"}.get(code, "sandbox_unavailable")
                answer.update(exit_status="error", exit_detail=infra, infra_error=infra,
                              duration_ms=max(int((self.clock() - started) * 1000), 0))
                return
        caller_ms = math.ceil((self.clock() - started) * 1000)
        own = [os.environ.get("AWS_SECRET_ACCESS_KEY"), os.environ.get("AWS_SESSION_TOKEN")]
        answer["duration_ms"] = caller_ms
        if reply.get("FunctionError"):
            self._function_error(raw, answer)
            return
        try:
            body = response_check.check(raw, exec_id=exec_id, code_sha256=answer["code_sha256"],
                                        caller_ms=caller_ms, secrets=own)
        except response_check.ResponseError as error:
            # Also "refused": this function checked the input, so a program may have forged it.
            answer.update(exit_status="invalid_result", exit_detail=str(error))
            return
        for key in ("exit_status", "exit_detail", "result_vars", "run_log", "stdout",
                    "stdout_truncated", "duration_ms", "peak_memory_mb", "python_version",
                    "leftover_processes"):
            answer[key] = body[key]

    def _function_error(self, raw: bytes, answer: dict) -> None:
        """The function ended without an answer. Only the kind is kept, never the message."""
        try:
            body = json.loads(raw.decode("utf-8"))
            kind, message = str(body.get("errorType", "")), str(body.get("errorMessage", ""))
        except (ValueError, AttributeError, RecursionError):
            kind, message = "", ""
        if "Task timed out" in message or kind == "Sandbox.Timedout":
            status, detail, infra = "timeout", "function_timeout", None
        elif "OutOfMemory" in kind or "signal: killed" in message:
            status, detail, infra = "memory", "function_memory", None
        elif kind in ("Runtime.ImportModuleError", "Runtime.HandlerNotFound"):
            status, detail, infra = "error", "sandbox_broken", "sandbox_broken"
        else:
            status, detail, infra = "error", "function_error", None
        answer.update(exit_status=status, exit_detail=detail, infra_error=infra)

    def _record(self, r: dict, code: str, inputs: list, answer: dict) -> dict:
        """Steps 12 and 13. Without the evidence the caller gets no result."""
        exec_id = answer["exec_id"]
        try:
            record = manifest.build(
                exec_id=exec_id, run_id=r["run_id"], question_id=r["question_id"],
                backend="lambda", package_sha256=self.package_sha256,
                python_version=answer["python_version"], model_id=r["model_id"],
                prompt_sha256=r["prompt_sha256"], contract_sha256=r["contract_sha256"],
                executor_contract_sha256=self.executor_sha, code_sha256=answer["code_sha256"],
                inputs=inputs, seeds=r["seeds"], duration_ms=answer["duration_ms"],
                peak_memory_mb=answer["peak_memory_mb"], exit_status=answer["exit_status"],
                stdout=answer["stdout"], stdout_truncated=answer["stdout_truncated"],
                result_vars=answer["result_vars"], run_log=answer["run_log"],
                replay_ok=answer["replay_ok"])
            data = manifest.manifest_bytes(record)
            response = {key: value for key, value in answer.items()
                        if key not in ("manifest", "manifest_sha256")}
            written = (
                self._put(exec_id, "code.py", code.encode("utf-8"))
                and self._put(exec_id, "response.json",
                              (json.dumps(response, sort_keys=True) + "\n").encode("utf-8"))
                and self._put(exec_id, "manifest.json", data))
        except (manifest.ManifestError, ValueError) as error:
            self.log(f"{exec_id}: no manifest: {type(error).__name__}")
            written = False
        if not written:
            return _answer(exec_id=exec_id, contract_sha256=r["contract_sha256"],
                           refusal_code="evidence_write_failed",
                           infra_error="evidence_write_failed")
        answer.update(manifest=record, manifest_sha256=canon.sha256_hex(data))
        self.log(f"{exec_id}: {answer['exit_status']}")
        return answer


def _live() -> Analyst:
    import boto3
    from botocore.config import Config

    once = Config(read_timeout=SANDBOX_READ_TIMEOUT_S, connect_timeout=5,
                  retries={"total_max_attempts": 1})
    short = Config(read_timeout=5, connect_timeout=3, retries={"total_max_attempts": 2})
    return Analyst(
        ssm=boto3.client("ssm", config=short),
        lambda_client=boto3.client("lambda", config=once),
        s3=boto3.client("s3", config=short),
        switch_param=os.environ["SWITCH_PARAM"],
        sandbox_function=os.environ["SANDBOX_FUNCTION"],
        runs_bucket=os.environ["RUNS_BUCKET"],
        sandbox_package_sha256=os.environ["SANDBOX_PACKAGE_SHA256"])


_ANALYST = None


def handler(event, context=None) -> dict:
    global _ANALYST
    if _ANALYST is None:
        _ANALYST = _live()
    return _ANALYST.handle(event, context.get_remaining_time_in_millis if context else None)
