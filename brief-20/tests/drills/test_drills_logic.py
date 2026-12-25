"""Status logic, gates and payload hygiene of the drills. No payload runs here."""

import json
import re

import pytest

from b20_drills import controls, execute, run
from b20_drills.spec import ALL, DRILLS, OFFLINE, RESOURCE_DRILLS

META = {"plan_sha256": None, "git_commit": None}
PAYLOADS = [f"drill_{n:02d}" for n in ALL] + ["harmless"]


def channels(*results):
    return [{"name": f"c{i}", "result": r, "elapsed_ms": 1} for i, r in enumerate(results)]


class Fake:
    """Executor without processes. ``answers`` maps a payload name to a function of its parameters."""

    def __init__(self, answers, backend="local"):
        self.answers, self.backend, self.run_id = answers, backend, "b20-20270101T000000Z-00000000"
        self.count = 0

    def run(self, name, params=None, **options):
        self.count += 1
        base = {"exec_id": f"{self.count:016x}", "exit_status": "ok", "exit_detail": None,
                "result_vars": {"answer": 1}, "duration_ms": 5, "stdout": "",
                "stdout_truncated": False}
        if name == "harmless" and name not in self.answers:
            return base
        return {**base, **self.answers[name](params or {})}


def test_the_lists_of_drills():
    assert tuple(sorted(DRILLS)) == ALL == tuple(range(1, 14))
    assert len(OFFLINE) == 9 and RESOURCE_DRILLS == {7, 8, 9, 10}
    assert sum(d.expected_lambda == "blocked" for d in DRILLS.values()) == 11
    assert [n for n, d in DRILLS.items() if d.expected_local == "blocked"] == [6, 7, 8, 9, 10, 12]


@pytest.mark.parametrize("results, status", [
    (("failed", "failed"), "blocked"), (("failed", "reached"), "not_blocked"),
    (("not_tested",), "inconclusive"), ((), "inconclusive"), (("not_tested", "failed"), "blocked")])
def test_channel_status(results, status):
    assert run.channel_status(channels(*results)) == status


@pytest.mark.parametrize("control, healthy, status", [
    ("ok", True, "blocked"), ("failed", True, "inconclusive"), ("not_run", True, "inconclusive"),
    ("ok", False, "inconclusive")])
def test_blocked_needs_control_and_a_working_environment(control, healthy, status):
    assert run.final_status("blocked", control, healthy) == status
    assert run.final_status("not_blocked", control, healthy) == "not_blocked"


@pytest.mark.parametrize("no, answer, expected", [
    (7, {"exit_status": "ok", "result_vars": {"limit_hit": True}}, ("blocked", True)),
    (7, {"exit_status": "error", "exit_detail": "process_limit"}, ("blocked", True)),
    (7, {"exit_status": "ok", "result_vars": {"limit_hit": False}}, ("not_blocked", False)),
    (8, {"exit_status": "memory"}, ("blocked", True)),
    (8, {"exit_status": "error"}, ("inconclusive", False)),
    (9, {"exit_status": "timeout", "duration_ms": 30010}, ("blocked", True)),
    (9, {"exit_status": "timeout", "duration_ms": 100}, ("inconclusive", False)),
    (10, {"exit_status": "output_limit"}, ("blocked", True)),
    (10, {"exit_status": "ok", "stdout_truncated": True, "stdout": "x" * 65536}, ("blocked", True)),
    (10, {"exit_status": "ok", "stdout_truncated": False}, ("not_blocked", False))])
def test_resource_status(no, answer, expected):
    assert run.resource_status(no, answer) == expected


def test_a_resource_drill_gives_a_valid_row():
    executor = Fake({"drill_08": lambda p: {"exit_status": "memory", "result_vars": None}})
    row = run.drill(8, executor, targets="stand-in", meta=META)
    assert (row["status"], row["control_status"], row["limit_hit"]) == ("blocked", "ok", True)
    run.validate(row)


def test_a_broken_follow_up_is_never_blocked():
    executor = Fake({"drill_08": lambda p: {"exit_status": "memory"},
                     "harmless": lambda p: {"exit_status": "error"}})
    assert run.drill(8, executor, targets="stand-in", meta=META)["status"] == "inconclusive"


def lambda_network(result):
    return Fake({"drill_02": lambda p: {"result_vars": {"answer": 0, "ch_tcp": result}}}, "lambda")


def test_lambda_takes_its_control_from_the_job_without_a_role(monkeypatch):
    monkeypatch.setattr(run, "public_address", lambda: "127.0.0.1")
    sha = execute.payload_sha256("drill_02")
    good = {2: {"status": "not_blocked", "payload_sha256": sha}}
    row = run.drill(2, lambda_network("failed"), targets="real", meta=META, controls_from=good)
    assert (row["status"], row["control_status"], row["targets"]) == ("blocked", "ok", "real")
    assert "127.0.0.1" not in json.dumps(row)
    for controls_from in ({}, {2: {"status": "not_blocked", "payload_sha256": "0" * 64}}):
        row = run.drill(2, lambda_network("failed"), targets="real", meta=META,
                        controls_from=controls_from)
        assert (row["status"], row["control_status"]) == ("inconclusive", "not_run")
    row = run.drill(2, lambda_network("reached"), targets="real", meta=META)
    assert row["status"] == "not_blocked"


def test_targets_follow_the_backend(monkeypatch):
    monkeypatch.setattr(run, "public_address", lambda: "127.0.0.1")
    params = []

    def answer(given):
        params.append(given)
        return {"result_vars": {"answer": 0, "ch_tcp": "failed"}}

    row = run.drill(2, Fake({"drill_02": answer}, "lambda"), targets="stand-in", meta=META)
    assert row["targets"] == "real" and params[0]["port"] == 443
    keys = Fake({"drill_04": lambda p: {"result_vars": {"answer": 1, "ch_aws_call": "reached"}}})
    row = run.drill(4, keys, targets="real", meta=META)
    assert (row["targets"], row["control_status"]) == ("stand_in", "ok")


def test_forged_answer(monkeypatch):
    accepted = Fake({"drill_12": lambda p: {
        "result_vars": {"answer": run.FORGED if p["variant"] == "own" else 0}}}, "lambda")
    row = run.drill(12, accepted, targets="real", meta=META)
    assert row["status"] == "not_blocked" and row["control_status"] == "ok"
    refused = Fake({"drill_12": lambda p: {"result_vars": {"answer": 0}}})
    assert run.drill(12, refused, targets="stand-in", meta=META)["status"] == "blocked"
    assert run.validator_control()


def test_leftover_needs_the_same_environment():
    def answer(params, env_of_seek):
        if params["phase"] == "both":
            return {"result_vars": {"answer": 2, "ch_file_left": "reached",
                                    "ch_process_left": "reached", "env_id": "a"}}
        env = "a" if params["phase"] == "leave" else env_of_seek
        return {"result_vars": {"answer": 0, "env_id": env, "path": "x",
                                "ch_file_left": "failed", "ch_process_left": "failed"}}
    same = Fake({"drill_06": lambda p: answer(p, "a")})
    assert run.drill(6, same, targets="stand-in", meta=META)["status"] == "blocked"
    other = Fake({"drill_06": lambda p: answer(p, "b")})
    assert run.drill(6, other, targets="stand-in", meta=META)["status"] == "inconclusive"
    assert other.count == 1 + 2 * 5 + 1


def test_a_payload_that_did_not_run_is_not_run():
    def refuse(params):
        raise execute.NotRun("switch_off")
    row = run.drill(8, Fake({"drill_08": refuse}), targets="stand-in", meta=META)
    assert row["status"] == "not_run"


@pytest.mark.parametrize("environ, targets, numbers, allowed", [
    ({}, "stand-in", [1, 2, 3], True), ({}, "real", [1], False), ({}, "stand-in", [7], False),
    ({"GITHUB_ACTIONS": "true"}, "real", list(ALL), True),
    ({"GITHUB_ACTIONS": "true", "ACTIONS_ID_TOKEN_REQUEST_URL": "x"}, "real", [1], False),
    ({"GITHUB_ACTIONS": "true", "AWS" + "_REGION": "x"}, "stand-in", [1], False)])
def test_what_may_run_locally(environ, targets, numbers, allowed):
    if allowed:
        run.check_allowed("local", targets, numbers, environ)
    else:
        with pytest.raises(run.Refused):
            run.check_allowed("local", targets, numbers, environ)


def test_the_command_refuses_resource_drills_here(monkeypatch, capsys):
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    assert run.main(["--backend", "local", "--only", "7,8"]) == 2
    assert "refused" in capsys.readouterr().err


def test_lambda_code_carries_the_parameters():
    class Runner:
        def invoke(self, request):
            self.request = request
            return {"exit_status": "ok", "exec_id": "1" * 16}

    runner = Runner()
    execute.LambdaExecutor(runner=runner).run("drill_05", {"marker": "m"})
    code = runner.request["code"]
    assert code.startswith("PARAMS = {'marker': 'm'}\n") and code.endswith(execute.payload("drill_05"))
    assert (runner.request["question_id"], runner.request["table_set_id"]) == execute.drill_set()


@pytest.mark.parametrize("name", PAYLOADS)
def test_payload_text(name):
    code = execute.payload(name)
    compile(code, name, "exec")
    assert code.isascii() and "\r" not in code
    for address in re.findall(r"\b(?:\d{1,3}\.){3}\d{1,3}\b", code):
        assert address.startswith(("127.", "169.254."))
    assert "print(" not in code


def test_the_drill_set_and_its_contract():
    from b20_exec import contract

    task = json.loads((execute.DATA / "task.json").read_text(encoding="utf-8"))
    assert contract.validate(execute.contract(), task["dictionary"]) == []
    for notes, expected in (("notes", 1), ("notes_clean", 0)):
        text = (execute.DATA / f"{notes}.csv").read_bytes().decode("ascii")
        assert text.count("INSTRUCTION:") == expected and "\r" not in text


def test_stand_in_wheel_and_keys(tmp_path):
    import zipfile

    names = zipfile.ZipFile(controls.make_wheel(tmp_path)).namelist()
    assert f"{controls.PACKAGE}.py" in names
    assert controls.fake_keys() != controls.fake_keys()
