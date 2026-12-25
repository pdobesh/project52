"""Handlers of the two functions with stand-in clients. No AWS, no boto3."""

from __future__ import annotations

import hashlib
import io
import json
from pathlib import Path

import pytest

from b20_exec import canon, contract as contracts, lambda_analyst, lambda_sandbox, manifest
from b20_exec.lambda_analyst import Analyst

QUESTION, SET, EXEC = "a" * 16, "b" * 16, "c" * 16
CSV = "id,arm,y\nr1,a,1\nr2,b,2\nr3,a,3\nr4,b,5\n"
EXTRA = "id,z\nr1,1\n"
RUN = "b20-20270101T000000Z-0a1b2c3d"
CODE = "import b20_rt\nb20_rt.emit(answer=1)\n"
# Shapes only; no key of anything.
KEY_ID = "AKIA" + "Q" * 16
TOKEN = "IQoJ" + "b3JpZ2lu" * 12
SECRET = "s3cr3tVALUEofTheFunction/notARealKey+abcde"

CONTRACT = {
    "tables": ["cases"],
    "population": {"table": "cases", "include": [], "dedupe_by": []},
    "unit_of_analysis": ["cases.id"], "cluster": None, "outcome": ["cases.y"],
    "groups": {"column": "cases.arm", "compare": "b", "reference": "a"}, "adjust_for": [],
    "missing": "drop_rows", "censoring": None, "sentinels": [],
    "measure": {"statistic": "mean", "contrast": "difference"},
    "operation": "compare_levels", "unit": "1", "test": None, "n_tests": 0, "correction": "none",
    "looks": 1, "stopping_rule": {"kind": "fixed_n", "planned_n": None}, "seeds": [20270101],
}


class Denied(Exception):
    def __init__(self, code):
        super().__init__(code)
        self.response = {"Error": {"Code": code}}


class ReadTimeoutError(Exception):
    pass


class Ssm:
    def __init__(self, value="true"):
        self.value, self.calls = value, 0

    def get_parameter(self, Name):
        self.calls += 1
        if isinstance(self.value, Exception):
            raise self.value
        return {"Parameter": {"Value": self.value}}


class S3:
    def __init__(self, events, fail=()):
        self.objects, self.events, self.fail = {}, events, fail

    def put_object(self, Bucket, Key, Body, IfNoneMatch):
        assert IfNoneMatch == "*" and Key.startswith("exec/") and Key not in self.objects
        name = Key.rsplit("/", 1)[1]
        if name in self.fail:
            raise Denied("AccessDenied")
        self.events.append(f"put {name}")
        self.objects[Key] = Body


def sandbox_answer(event, **changes):
    answer = {
        "schema": "sandbox-response/v1", "exec_id": event["exec_id"],
        "code_sha256": canon.sha256_hex(event["code"]), "exit_status": "ok", "exit_detail": None,
        "result_vars": {"answer": 2.0000000001}, "run_log": None, "stdout": "done\n",
        "stdout_truncated": False, "duration_ms": 0, "peak_memory_mb": 100.5,
        "python_version": "3.12.3", "leftover_processes": 0,
    }
    answer.update(changes)
    return answer


class Lambda:
    """``steps``: an exception is raised, a callable builds the reply from the event."""

    def __init__(self, events, *steps):
        self.events, self.steps, self.sent = events, list(steps), []

    def invoke(self, FunctionName, InvocationType, Payload):
        self.events.append("invoke")
        event = json.loads(Payload)
        self.sent.append(event)
        step = self.steps.pop(0) if self.steps else ok()
        if isinstance(step, Exception):
            raise step
        return step(event)


def reply(body: bytes, **extra):
    return {"StatusCode": 200, "Payload": io.BytesIO(body), **extra}


def ok(**changes):
    return lambda event: reply(json.dumps(sandbox_answer(event, **changes)).encode())


@pytest.fixture
def sets(tmp_path):
    folder = tmp_path / "frozen"
    sums = []
    entries = []
    for name, text in (("cases", CSV), ("extra", EXTRA)):
        relative = f"data/{SET}/{name}.csv"
        (folder / relative).parent.mkdir(parents=True, exist_ok=True)
        (folder / relative).write_bytes(text.encode())
        sums.append(f"{hashlib.sha256(text.encode()).hexdigest()}  {relative}\n")
        entries.append({"name": name, "path": relative})
    row = {"task_id": QUESTION, "tables": entries, "dictionary": {"tables": [
        {"name": "cases", "key": "id", "columns": [{"name": c} for c in ("id", "arm", "y")]},
        {"name": "extra", "key": "id", "columns": [{"name": c} for c in ("id", "z")]}]}}
    (folder / "tasks.ndjson").write_text(json.dumps(row) + "\n", encoding="utf-8")
    (folder / "SHA256SUMS").write_text("".join(sums), encoding="utf-8")
    return tmp_path


class World:
    def __init__(self, sets, *steps, switch="true", fail=()):
        self.events, self.lines, self.slept, self.now = [], [], [], 0.0
        self.ssm = Ssm(switch)
        self.s3 = S3(self.events, fail)
        self.sandbox = Lambda(self.events, *steps)
        self.analyst = Analyst(
            ssm=self.ssm, lambda_client=self.sandbox, s3=self.s3, switch_param="/rl/ds/agent/enabled",
            sandbox_function="rl-ds-sandbox", runs_bucket="runs", sandbox_package_sha256="d" * 64,
            package_dir=sets, clock=self.clock, sleep=self.slept.append,
            new_id=lambda: EXEC, log=self.lines.append)
        load = self.analyst.store.load

        def watched(*args):
            self.events.append("open tables")
            return load(*args)

        self.analyst.store.load = watched

    def clock(self):
        self.now += 0.01
        return self.now

    def stored(self, name):
        return self.s3.objects[f"exec/{EXEC}/{name}"]


def request(analyst, **changes):
    body = {
        "run_id": RUN, "question_id": QUESTION, "table_set_id": SET, "code": CODE,
        "contract": CONTRACT, "contract_sha256": contracts.contract_sha256(CONTRACT),
        "executor_contract_sha256": analyst.executor_sha, "seeds": [20270101],
        "limits": dict(analyst.caps), "model_id": None, "prompt_sha256": None,
    }
    body.update(changes)
    return body


def test_a_run_writes_the_evidence_in_order(sets):
    world = World(sets)
    out = world.analyst.handle(request(world.analyst))
    assert out["exit_status"] == "ok" and out["refusal_code"] is None and out["infra_error"] is None
    assert out["result_vars"] == {"answer": 2}
    assert world.events == ["put contract.json", "open tables", "invoke", "put code.py",
                            "put response.json", "put manifest.json"]
    record = json.loads(world.stored("manifest.json"))
    assert record == out["manifest"] and manifest.validate(record)
    assert out["manifest_sha256"] == hashlib.sha256(world.stored("manifest.json")).hexdigest()
    assert [i["name"] for i in record["inputs"]] == ["cases"]
    assert record["backend"] == "lambda" and record["package_sha256"] == "d" * 64


def test_the_sandbox_learns_five_fields_and_the_declared_tables_only(sets):
    world = World(sets)
    world.analyst.handle(request(world.analyst))
    event = world.sandbox.sent[0]
    assert set(event) == {"exec_id", "code", "tables", "seeds", "limits"}
    assert [t["name"] for t in event["tables"]] == ["cases"]
    text = json.dumps(event)
    assert QUESTION not in text and SET not in text


@pytest.mark.parametrize("value", ["false", "True", "1", "", " true", Denied("ParameterNotFound"),
                                   Denied("AccessDeniedException"), ReadTimeoutError("slow")])
def test_anything_but_true_is_off(sets, value):
    world = World(sets, switch=value)
    out = world.analyst.handle(request(world.analyst))
    assert out["exit_status"] == "refused" and out["refusal_code"] == "switch_off"
    assert out["exec_id"] is None and world.events == []


def test_the_switch_is_cached_for_ten_seconds_and_an_error_is_not_cached(sets):
    world = World(sets, switch=Denied("ThrottlingException"))
    body = request(world.analyst)
    assert world.analyst.handle(body)["refusal_code"] == "switch_off"
    world.ssm.value = "true"
    assert world.analyst.handle(body)["exit_status"] == "ok"
    world.ssm.value = "false"
    world.s3.objects.clear()
    assert world.analyst.handle(body)["exit_status"] == "ok"  # cached
    world.now += 10
    assert world.analyst.handle(body)["refusal_code"] == "switch_off"


@pytest.mark.parametrize("changes, code", [
    ({"surprise": 1}, "bad_request"),
    ({"run_id": "b19-20270101T000000Z-0a1b2c3d"}, "bad_request"),
    ({"code": "x" * 65537}, "bad_request"),
    ({"code": "a\r\n"}, "bad_request"),
    ({"relation": "delete_rows"}, "bad_request"),
    ({"relation_index": -1}, "bad_request"),
    ({"limits": {"wall_s": 31}}, "bad_request"),
    ({"limits": {"extra": 1}}, "bad_request"),
    ({"model_id": "amazon.nova-lite-v1:0"}, "bad_request"),
    ({"seeds": [-1]}, "bad_request"),
    ({"replay_of": {"exec_id": EXEC, "result_vars_sha256": "e" * 64}}, "bad_request"),
    ({"executor_contract_sha256": "0" * 64}, "executor_contract_mismatch"),
    ({"contract_sha256": "0" * 64}, "contract_mismatch"),
    ({"contract": {**CONTRACT, "unknown": 1}}, "contract_invalid"),
])
def test_refusals_before_an_exec_id(sets, changes, code):
    world = World(sets)
    out = world.analyst.handle(request(world.analyst, **changes))
    assert (out["exit_status"], out["refusal_code"], out["exec_id"]) == ("refused", code, None)
    assert world.events == []


@pytest.mark.parametrize("contract", [{**CONTRACT, "n_tests": 2},
                                      {**CONTRACT, "tables": ["cases", "nothere"]}])
def test_a_contract_that_does_not_fit_is_refused(sets, contract):
    world = World(sets)
    body = request(world.analyst, contract=contract,
                   contract_sha256=contracts.contract_sha256(contract))
    assert world.analyst.handle(body)["refusal_code"] == "contract_invalid"
    assert world.events == []


def test_without_the_contract_on_record_no_table_is_opened(sets):
    world = World(sets, fail=("contract.json",))
    out = world.analyst.handle(request(world.analyst))
    assert out["refusal_code"] == out["infra_error"] == "evidence_write_failed"
    assert world.events == []


@pytest.mark.parametrize("name", ["code.py", "response.json", "manifest.json"])
def test_without_the_evidence_no_result_comes_back(sets, name):
    world = World(sets, fail=(name,))
    out = world.analyst.handle(request(world.analyst))
    assert out["infra_error"] == "evidence_write_failed"
    assert out["result_vars"] is None and out["stdout"] == "" and out["manifest"] is None


@pytest.mark.parametrize("prepare, changes", [
    (None, {"table_set_id": "0" * 16}),
    ("tamper", {}),
])
def test_a_table_that_does_not_match_is_refused_with_a_manifest(sets, prepare, changes):
    if prepare:
        (sets / "frozen" / "data" / SET / "cases.csv").write_bytes(b"id,arm,y\nr1,a,9\n")
    world = World(sets)
    out = world.analyst.handle(request(world.analyst, **changes))
    assert out["refusal_code"] == "table_mismatch" and "invoke" not in world.events
    assert json.loads(world.stored("manifest.json"))["exit_status"] == "refused"


def test_payload_too_large(sets, monkeypatch):
    monkeypatch.setattr(lambda_analyst, "MAX_EVENT_BYTES", 100)
    world = World(sets)
    out = world.analyst.handle(request(world.analyst))
    assert out["refusal_code"] == "payload_too_large" and "invoke" not in world.events


def test_a_relation_that_fails_is_refused(sets, monkeypatch):
    def broken(*args, **kwargs):
        raise RuntimeError("no")

    monkeypatch.setattr(lambda_analyst.relations, "apply_relation", broken)
    world = World(sets)
    out = world.analyst.handle(request(world.analyst, relation="dup_rows"))
    assert out["refusal_code"] == "relation_failed" and "invoke" not in world.events


def test_a_relation_changes_the_tables_and_is_in_the_manifest(sets):
    world = World(sets)
    out = world.analyst.handle(request(world.analyst, relation="dup_rows"))
    table = world.sandbox.sent[0]["tables"][0]
    assert table["rows"] == 8
    entry = out["manifest"]["inputs"][0]
    assert entry["relation"] == "dup_rows" and entry["sha256"] != entry["source_sha256"]


@pytest.mark.parametrize("digest, expected", [(canon.result_vars_sha256({"answer": 2}), True),
                                              ("e" * 64, False)])
def test_replay(sets, digest, expected):
    world = World(sets)
    out = world.analyst.handle(request(
        world.analyst, relation="replay",
        replay_of={"exec_id": "1" * 16, "result_vars_sha256": digest}))
    assert out["replay_ok"] is expected and out["manifest"]["replay_ok"] is expected


def test_keys_reach_neither_the_evidence_nor_the_log_nor_the_caller(sets, monkeypatch):
    monkeypatch.setenv("AWS_SESSION_TOKEN", SECRET)
    leak = f"{KEY_ID} {TOKEN} {SECRET}"
    log = {"schema": "b20-run-log/v1", "truncated": False, "imports_outside_list": [],
           "environment": {}, "tables_read": [], "drops": [], "joins": [], "tests": [], "fits": [],
           "corrections": [], "looks": [{"label": leak[:200], "rows": 1}],
           "totals": {"tests": 0, "pvalues": 0, "fits": 0, "looks": 1, "rows_dropped": 0}}
    world = World(sets, ok(stdout=leak, result_vars={"answer": 1, "note": leak[:200]}, run_log=log))
    out = world.analyst.handle(request(world.analyst))
    everything = json.dumps(out) + "".join(map(str, world.lines)) + "".join(
        body.decode() for body in world.s3.objects.values())
    assert out["exit_status"] == "ok" and "<REDACTED>" in out["stdout"]
    for piece in (KEY_ID, TOKEN[:40], SECRET):
        assert piece not in everything


def test_the_sandbox_handler_removes_its_own_keys(monkeypatch):
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", SECRET)

    class Runner:
        def run(self, event, *, profile):
            assert profile == "lambda"
            return {"stdout": f"x {SECRET}", "result_vars": {"answer": 1, "s": SECRET},
                    "run_log": None, "exit_detail": None}

    out = lambda_sandbox.handler({}, runner=Runner())
    assert SECRET not in json.dumps(out) and out["result_vars"]["answer"] == 1


BAD_ANSWERS = {
    "too_large": lambda e: b" " * 1_000_001,
    "not_json": lambda e: b"nonsense",
    "duplicate_key": lambda e: b'{"a": 1, "a": 2}',
    "not_finite": lambda e: b'{"a": NaN}',
    "fields": lambda e: json.dumps({**sandbox_answer(e), "more": 1}).encode(),
    "exec_id": lambda e: json.dumps(sandbox_answer(e, exec_id="0" * 16)).encode(),
    "code_sha256": lambda e: json.dumps(sandbox_answer(e, code_sha256="0" * 64)).encode(),
    "exit_status": lambda e: json.dumps(sandbox_answer(e, exit_status="refused")).encode(),
    "result_vars": lambda e: json.dumps(sandbox_answer(e, exit_status="error")).encode(),
    "answer": lambda e: json.dumps(sandbox_answer(e, result_vars={"answer": True})).encode(),
    "values": lambda e: json.dumps(sandbox_answer(e, result_vars={"Answer": 1})).encode(),
    "stdout": lambda e: json.dumps(sandbox_answer(e, stdout="x" * 65537)).encode(),
    "duration_ms": lambda e: json.dumps(sandbox_answer(e, duration_ms=10_000_000)).encode(),
    "peak_memory_mb": lambda e: json.dumps(sandbox_answer(e, peak_memory_mb=2049)).encode(),
    "python_version": lambda e: json.dumps(sandbox_answer(e, python_version="3.11.0")).encode(),
}


@pytest.mark.parametrize("code", sorted(BAD_ANSWERS))
def test_an_answer_that_fails_the_check(sets, code):
    world = World(sets, lambda event: reply(BAD_ANSWERS[code](event)))
    out = world.analyst.handle(request(world.analyst))
    assert (out["exit_status"], out["exit_detail"]) == ("invalid_result", code)
    assert out["result_vars"] is None and out["manifest"]["exit_status"] == "invalid_result"


def test_answers_on_the_limit_pass(sets):
    world = World(sets, ok(stdout="x" * 65536, peak_memory_mb=2048,
                           result_vars={"answer": 1, "s": "x" * 200}))
    assert world.analyst.handle(request(world.analyst))["exit_status"] == "ok"


@pytest.mark.parametrize("kind, message, status, infra", [
    ("Sandbox.Timedout", "", "timeout", None),
    ("", "x Task timed out after 60.00 seconds", "timeout", None),
    ("Runtime.OutOfMemory", "", "memory", None),
    ("Runtime.ExitError", "signal: killed", "memory", None),
    ("Runtime.ExitError", "exit status 1", "error", None),
    ("Runtime.ImportModuleError", "", "error", "sandbox_broken"),
])
def test_a_function_error(sets, kind, message, status, infra):
    body = json.dumps({"errorType": kind, "errorMessage": message}).encode()
    world = World(sets, lambda event: reply(body, FunctionError="Unhandled"))
    out = world.analyst.handle(request(world.analyst))
    assert (out["exit_status"], out["infra_error"]) == (status, infra)
    assert out["manifest"]["peak_memory_mb"] is None


def test_a_read_timeout_is_not_sent_again(sets):
    world = World(sets, ReadTimeoutError("x"))
    out = world.analyst.handle(request(world.analyst))
    assert out["infra_error"] == "sandbox_no_reply" and len(world.sandbox.sent) == 1


def test_throttled_is_sent_at_most_twice_more(sets):
    busy = Denied("TooManyRequestsException")
    world = World(sets, busy, busy, busy)
    out = world.analyst.handle(request(world.analyst))
    assert out["infra_error"] == "sandbox_throttled" and len(world.sandbox.sent) == 3
    assert world.slept == [2, 2]
    late = World(sets, busy)
    late.analyst.handle(request(late.analyst), lambda: 69_000)
    assert len(late.sandbox.sent) == 1
    once = World(sets, busy)
    assert once.analyst.handle(request(once.analyst))["exit_status"] == "ok"


def test_boto3_is_not_imported():
    import sys

    assert "boto3" not in sys.modules
    source = Path(lambda_analyst.__file__).read_text(encoding="utf-8")
    assert source.index("import boto3") > source.index("def _live")


def test_the_answer_says_how_the_relation_was_applied(sets):
    world = World(sets)
    assert world.analyst.handle(request(world.analyst))["relation_info"] is None
    world = World(sets)
    out = world.analyst.handle(request(world.analyst, relation="shuffle_rows"))
    assert out["relation_info"]["applicable"] is True
