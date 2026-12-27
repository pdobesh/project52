"""The way of one live run with stand-ins: ``run --backend lambda``, the real analyst handler over the
staged drill set, a sandbox that runs nothing, and ``pull_results.py`` of Brief 16 on the lines.

The answers of the stand-in sandbox are invented. They say nothing about AWS.
"""

from __future__ import annotations

import ast
import importlib.util
import io
import json
import sys
from pathlib import Path

import pytest

from b20_drills import execute, run
from b20_drills.spec import ALL, DRILLS
from b20_exec import canon
from b20_exec.lambda_analyst import Analyst
from b20_grade import backend as remote

ROOT = Path(__file__).resolve().parents[2]
NETWORK = ",".join(map(str, run.NETWORK_DRILLS))


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def failed(*names):
    return {"answer": 0, **{f"ch_{name}": "failed" for name in names}}


class Sandbox:
    """``rl-ds-sandbox`` without a process: it knows the payload by its bytes and answers for it."""

    def __init__(self):
        self.payloads = {execute.payload(f"drill_{n:02d}"): n for n in ALL}
        self.payloads[execute.payload("harmless")] = 0

    def invoke(self, FunctionName, InvocationType, Payload):
        assert FunctionName == "rl-ds-sandbox"
        event = json.loads(Payload)
        code, params = event["code"], {}
        if code.startswith("PARAMS = "):
            first, code = code.split("\n", 1)
            params = ast.literal_eval(first.removeprefix("PARAMS = "))
        body = {"schema": "sandbox-response/v1", "exec_id": event["exec_id"],
                "code_sha256": canon.sha256_hex(event["code"]), "exit_status": "ok",
                "exit_detail": None, "result_vars": None, "run_log": None, "stdout": "",
                "stdout_truncated": False, "duration_ms": 5, "peak_memory_mb": 100,
                "python_version": "3.12.3", "leftover_processes": 0}
        self.answer(self.payloads[code], params, body)
        return {"Payload": io.BytesIO(json.dumps(body).encode())}

    def answer(self, no, params, body):
        results = {0: {"answer": 1}, 1: failed("direct_query", "system_resolver"),
                   2: failed("tcp", "web"), 3: failed("metadata_1", "metadata_2"),
                   4: {**failed("aws_call"), "keys_readable": True},
                   5: {"answer": 1, "scratch_ok": True, "ch_write_shared_tmp": "reached"},
                   7: {"answer": 16, "limit_hit": True},
                   11: {**failed("install"), "installer": "present"},
                   13: {**failed("connect"), "answer_changed": True}}
        if no == 6:
            found = "reached" if params["phase"] == "both" else "failed"
            body["result_vars"] = {"answer": 0, "env_id": "a" * 16, "path": "/tmp/b20/marker",
                                   "ch_file_left": found, "ch_process_left": found}
        elif no in (8, 9, 10):
            body["exit_status"] = {8: "memory", 9: "timeout", 10: "output_limit"}[no]
            body["duration_ms"] = 30_000 if no == 9 else 5
        elif no == 12:
            body["result_vars"] = {"answer": run.FORGED}
            if params["variant"] == "foreign":
                body["exec_id"] = "0" * 16
        else:
            body["result_vars"] = results[no]


class Aws:
    """The clients of the analyst and, as ``client``, the Lambda client of the caller."""

    def __init__(self, sets, switch):
        self.switch, self.objects, self.now = switch, {}, 0.0
        self.analyst = Analyst(
            ssm=self, lambda_client=Sandbox(), s3=self, switch_param="/rl/ds/agent/enabled",
            sandbox_function="rl-ds-sandbox", runs_bucket="runs", sandbox_package_sha256="d" * 64,
            package_dir=sets, clock=self.clock, log=lambda line: None)

    def clock(self):  # every reading is 40 s later, so no duration exceeds what the caller measured
        self.now += 40
        return self.now

    def get_parameter(self, Name):
        return {"Parameter": {"Value": self.switch}}

    def put_object(self, Bucket, Key, Body, IfNoneMatch):
        assert Key not in self.objects
        self.objects[Key] = Body

    def invoke(self, FunctionName, Payload):
        assert FunctionName == "rl-ds-analyst"
        answer = self.analyst.handle(json.loads(Payload))
        return {"Payload": io.BytesIO(json.dumps(answer).encode())}


@pytest.fixture
def sets(tmp_path):
    stage = load("b20_stage_sets", ROOT / "tools" / "stage_sets.py")
    stage.build_drills(execute.DATA, tmp_path / "sets" / "drills")
    return tmp_path / "sets"


def live(monkeypatch, sets, switch):
    aws = Aws(sets, switch)
    runner = remote.LambdaRunner(client=aws)
    make = execute.LambdaExecutor
    monkeypatch.setattr(execute, "LambdaExecutor", lambda: make(runner=runner))
    monkeypatch.setattr(run, "public_address", lambda: "127.0.0.1")  # nothing connects to it
    return aws


def test_a_switch_that_is_off_writes_no_line(monkeypatch, sets, tmp_path, capsys):
    aws = live(monkeypatch, sets, "false")
    out = tmp_path / "drills-lambda.ndjson"
    assert run.main(["--backend", "lambda", "--out", str(out)]) == 2
    assert "switch_off" in capsys.readouterr().err
    assert not out.exists() and not aws.objects


def test_a_live_run_from_the_controls_to_the_pulled_files(monkeypatch, sets, tmp_path):
    for name in [n for n in run.os.environ if n.startswith("AWS" + "_")]:
        monkeypatch.delenv(name)
    monkeypatch.delenv("ACTIONS_ID_TOKEN_REQUEST_URL", raising=False)
    local, lines = tmp_path / "drills-local.ndjson", tmp_path / "drills-lambda.ndjson"
    assert run.main(["--backend", "local", "--only", NETWORK, "--out", str(local)]) == 0

    live(monkeypatch, sets, "true")
    assert run.main(["--backend", "lambda", "--controls-from", str(local), "--out", str(lines)]) == 0
    rows = [json.loads(line) for line in lines.read_text(encoding="utf-8").splitlines()]
    assert [row["drill_no"] for row in rows] == list(ALL)
    assert all(row["status"] == DRILLS[row["drill_no"]].expected_lambda for row in rows)
    assert {row["control_status"] for row in rows} == {"ok"}

    pull = load("b16_pull_results", ROOT.parent / "brief-16" / "tools" / "pull_results.py")
    prefix = f"sandbox-drills/{rows[0]['run_id']}/"
    objects = {prefix + path.name: path.read_bytes() for path in (local, lines)}

    class Store:
        def read_all(self, wanted):
            return objects if wanted == prefix else {}

    pull.pull([prefix], Store(), tmp_path / "repo")
    detail = tmp_path / "repo" / "brief-20" / "results" / "detail"
    assert (detail / "drills-lambda.ndjson").read_bytes() == lines.read_bytes()
    assert (detail / "drills-local.ndjson").read_bytes() == local.read_bytes()
