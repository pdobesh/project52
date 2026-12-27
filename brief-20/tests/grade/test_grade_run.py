"""The exit codes of the demo, with a stand-in backend and a stand-in set."""

import hashlib
import json

import pytest

from b20_exec import canon, run
from b20_exec.local import LocalRefused
from b20_grade.backend import BackendError, LambdaRunner

QID = "0123456789abcdef"
RESULT = {"answer": 3.0}


@pytest.fixture
def world(tmp_path):
    set_folder, traps = tmp_path / "set", tmp_path / "traps"
    table = "a\n1\n"
    (set_folder / "data" / ("b" * 16)).mkdir(parents=True)
    (set_folder / "data" / ("b" * 16) / "t.csv").write_bytes(table.encode())
    entry = {"name": "t", "path": f"data/{'b' * 16}/t.csv",
             "sha256": hashlib.sha256(table.encode()).hexdigest(), "rows": 1}
    (set_folder / "tasks.ndjson").write_text(json.dumps({"task_id": QID, "tables": [entry]}) + "\n")
    (set_folder / "dgp.yaml").write_text(json.dumps(
        {"tasks": [{"task_id": QID, "family": "simpson_reversal"}]}))
    (traps / "simpson_reversal").mkdir(parents=True)
    (traps / "simpson_reversal" / "reference.py").write_bytes(b"emit(answer=x)\n")
    (traps / "simpson_reversal" / "contract.json").write_text("{}")
    schema = tmp_path / "schema.json"
    schema.write_text(json.dumps({"type": "object", "required": ["exec_id"]}))
    return {"set_folder": set_folder, "traps": traps, "schema": schema, "scratch": tmp_path}


def response(**extra):
    return {"exec_id": "c" * 16, "exit_status": "ok", "result_vars": RESULT,
            "manifest": {"exec_id": "c" * 16, "duration_ms": 12}, **extra}


class Client:
    def __init__(self, reply):
        self.reply, self.requests = reply, []

    def invoke(self, request):
        self.requests.append(request)
        if isinstance(self.reply, Exception):
            raise self.reply
        return self.reply


def call(world, reply, *extra, backend="local"):
    client = Client(reply)
    runner = client if backend == "lambda" else (lambda *a: client.invoke(a))
    pytest.importorskip("jsonschema")
    code = run.main(["--backend", backend, "--question", QID, "--script", "reference", *extra],
                    runner=runner, **world)
    return code, client


def test_ok_and_expect(world, capsys):
    digest = canon.result_vars_sha256(RESULT)
    assert digest == hashlib.sha256(b'{"answer":3}\n').hexdigest()
    assert call(world, response(), "--expect", digest)[0] == 0
    out = capsys.readouterr().out
    assert f"result_vars_sha256: {digest}" in out and f"ev:exec:{'c' * 16}" in out
    assert call(world, response(), "--expect", "0" * 64)[0] == 6


@pytest.mark.parametrize("reply,code", [
    (response(exit_status="error", result_vars=None), 1),
    (response(exit_status="refused", refusal_code="switch_off"), 3),
    (response(infra_error="throttled"), 4),
    (BackendError("no route"), 4),
    (LocalRefused("not_listed"), 3),
    (response(manifest={}), 5),
])
def test_exit_codes(world, reply, code):
    assert call(world, reply)[0] == code


def test_bad_arguments(world):
    for extra in (["--repeat", "21"], ["--expect", "x"], ["--script", "other"]):
        assert call(world, response(), *extra)[0] == 2
    assert run.main(["--backend", "local", "--question", "f" * 16, "--script", "reference"],
                    runner=lambda *a: None, **world) == 2


def test_request_names_no_family_and_no_script(world, monkeypatch, tmp_path):
    (tmp_path / "sandbox").mkdir()
    (tmp_path / "sandbox" / "executor-contract-v1.md").write_bytes(b"contract\n")
    monkeypatch.setattr("b20_grade.backend.BRIEF", tmp_path)
    code, client = call(world, response(), backend="lambda")
    text = json.dumps(client.requests[0])
    assert code == 0 and "simpson" not in text and "reference" not in text
    assert client.requests[0]["relation"] == "none" and client.requests[0]["model_id"] is None


def test_timing_and_no_account_id(world, tmp_path, capsys):
    path = tmp_path / "timing.json"
    assert call(world, response(), "--repeat", "3", "--timing", str(path))[0] == 0
    assert json.loads(path.read_text())[0]["summary"]["duration_ms"] == {"max": 12, "median": 12}
    account = "1" * 12

    class Failing:
        def invoke(self, **kwargs):
            raise RuntimeError(f"denied for {account}")

    with pytest.raises(BackendError) as caught:
        LambdaRunner(Failing()).invoke({})
    assert account not in str(caught.value) and "<ACCT>" in str(caught.value)


@pytest.mark.parametrize("relation", ["dup_rows", "replay"])
def test_a_relation_and_a_replay_on_local(world, relation):
    pytest.importorskip("jsonschema")
    seen = []

    def fake(**request):
        seen.append(request)
        return response(replay_ok=relation == "replay" or None)

    plain = []
    code = run.main(["--backend", "local", "--question", QID, "--script", "reference",
                     "--relation", relation],
                    runner=lambda *a: plain.append(a) or response(), run_local=fake, **world)
    assert code == 0
    assert seen[0]["relation"] == relation and seen[0]["dictionary"] == {} and seen[0]["model_id"] is None
    assert len(plain) == (relation == "replay")  # the first run of a replay is an ordinary one
    expected = canon.result_vars_sha256(RESULT) if relation == "replay" else None
    assert seen[0].get("replay_result_sha256") == expected


def test_an_invalid_contract_has_no_local_check(world):
    assert run.main(["--backend", "local", "--question", QID, "--script", "reference",
                     "--invalid-contract"], runner=lambda *a: None, **world) == 2
