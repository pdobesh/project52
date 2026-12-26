"""The queue against the stand-in: contract cases, pacing, limits, storage, resume and the stop rule."""

import ast
import copy
import json
import subprocess
import sys
from pathlib import Path

import pytest
from evalqueue import Attempt, ModelCallError, Queue, Refused, nova_lite_cost
from evalqueue import core as core_module
from evalqueue import rows as row_rules
from evalqueue.contract import CASES, RESPONSE, run_case
from evalqueue.fake import FakeBackend
from jsonschema import Draft202012Validator

BRIEF = Path(__file__).resolve().parents[1]
PLAN, CONFIG = "a" * 64, "c0ffee11"
CASE_LIST = json.loads(CASES.read_text(encoding="utf-8"))["cases"]
MESSAGE = [{"role": "user", "content": [{"text": "SECRET-PROMPT"}]}]


def row(arm="A", **changes):
    return {
        "arm": arm, "outcome": "correct", "is_correct": True, "violation": False, "input_tokens": 10,
        "output_tokens": 2, "cost_usd": "0.000001", "latency_ms": 1.0, **changes,
    }  # fmt: skip


def attempts(n, arms=("A",)):
    return [Attempt(f"task-{i}", 1, arms) for i in range(n)]


def handle(attempt, call):
    for _ in attempt.arms:
        call(messages=MESSAGE)
    return [row(arm) for arm in attempt.arms]


def queue(backend, calls=1, suite="b16-ab", **changes):
    return Queue(suite, backend, PLAN, CONFIG, calls, **changes)


def result_rows(backend):
    return [
        json.loads(line)
        for name in backend.list_names("attempts/")
        for line in backend.store[name].decode().splitlines()
    ]


@pytest.mark.parametrize("case", CASE_LIST, ids=lambda case: case["id"])
def test_contract_case(case):
    assert run_case(case) == []


def test_contract_covers_the_required_cases_and_every_twin_exists():
    ids = {case["id"] for case in CASE_LIST}
    assert {case["twin"] for case in CASE_LIST} <= ids
    assert {"lease-lost", "cap-exceeded", "attempt-cap-exceeded", "resume-without-repeats"} <= ids
    assert {"unfinished-attempt-repeats", "two-rows", "other-plan", "time-used-up"} <= ids


@pytest.mark.parametrize("field", ["exit_code", "calls_sent", "calls_counted", "stored_attempts", "stored_rows"])
def test_contract_runner_notices_a_wrong_number(field):
    case = copy.deepcopy(CASE_LIST[1])
    case["steps"][0]["expect"][field] += 1
    assert len(run_case(case)) == 1


def test_contract_runs_without_boto3_as_other_briefs_call_it():
    code = (
        "import sys, runpy; sys.modules['boto3'] = None; sys.modules['botocore'] = None\n"
        "runpy.run_module('evalqueue.contract', run_name='__main__')"
    )
    done = subprocess.run([sys.executable, "-c", code], cwd=BRIEF, capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
    assert "0 problem(s)" in done.stdout


def test_only_the_aws_backend_imports_boto3():
    users = set()
    for path in (BRIEF / "evalqueue").glob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            names = [a.name for a in node.names] if isinstance(node, ast.Import) else []
            names += [node.module or ""] if isinstance(node, ast.ImportFrom) else []
            if any(name.split(".")[0] in ("boto3", "botocore") for name in names):
                users.add(path.name)
    assert users == {"aws.py"}


# Pace and limits


@pytest.mark.parametrize(("rpm", "latency"), [(8, 1.0), (8, 20.0), (3, 0.0)])
def test_calls_keep_the_pace(rpm, latency):
    backend = FakeBackend(lambda _: RESPONSE, rpm_cap=rpm, latency_s=latency)
    assert queue(backend).run(attempts(20), handle) == 0
    gaps = [b - a for a, b in zip([0.0, *backend.sent_at], backend.sent_at)]
    assert min(gaps) >= 60 / rpm
    assert max(gaps) <= max(60 / rpm, latency) + 1e-9  # and it does not wait longer than it must


def test_a_job_ends_at_its_call_limit_with_75_and_a_resume_finishes(monkeypatch):
    monkeypatch.setattr(core_module, "JOB_CALLS", 5)
    backend = FakeBackend(lambda _: RESPONSE)
    assert queue(backend, 2).run(attempts(4, ("A", "B")), handle) == 75
    assert len(backend.requests) == 4  # a third attempt would need a sixth call
    monkeypatch.setattr(core_module, "JOB_CALLS", 2400)
    again = FakeBackend(lambda _: RESPONSE, store=backend.store, budget=backend.budget)
    assert queue(again, 2, resume=True).run(attempts(4, ("A", "B")), handle) == 0
    assert backend.budget["calls"] == 8


def test_the_call_cap_of_the_brief_is_not_reset_by_a_resume(monkeypatch):
    monkeypatch.setattr(core_module, "JOB_CALLS", 3)
    backend = FakeBackend(lambda _: RESPONSE, call_cap=5)
    assert queue(backend).run(attempts(8), handle) == 75
    assert backend.budget["calls"] == 3
    again = FakeBackend(lambda _: RESPONSE, call_cap=5, store=backend.store, budget=backend.budget)
    assert queue(again, resume=True).run(attempts(8), handle) != 0
    assert backend.budget["calls"] == 5 and len(backend.requests) + len(again.requests) == 5


def test_a_failed_call_stays_counted_and_a_repeat_is_a_new_call():
    answers = iter([ModelCallError("ThrottlingException"), RESPONSE])

    def respond(_):
        answer = next(answers)
        if isinstance(answer, Exception):
            raise answer
        return answer

    def with_repeat(attempt, call):
        try:
            call(messages=MESSAGE)
        except ModelCallError:
            call(messages=MESSAGE)
        return [row()]

    backend = FakeBackend(respond)
    assert queue(backend, 2).run(attempts(1), with_repeat) == 0
    assert backend.budget["calls"] == 2


def test_a_failed_call_that_nobody_catches_ends_with_1_and_stores_nothing():
    def respond(_):
        raise ModelCallError("ThrottlingException")

    backend = FakeBackend(respond)
    assert queue(backend).run(attempts(2), handle) == 1
    assert backend.budget["calls"] == 1 and result_rows(backend) == []


def test_a_script_cannot_swallow_a_lost_lease():
    backend = FakeBackend(lambda _: RESPONSE)
    backend.lose_lease()

    def greedy(attempt, call):
        for _ in range(3):
            try:
                call(messages=MESSAGE)
            except Exception:
                pass
        return [row()]

    assert queue(backend, 3).run(attempts(1), greedy) == 4
    assert backend.requests == [] and backend.budget["calls"] == 0 and result_rows(backend) == []


def test_a_lease_that_nobody_renews_stops_the_calls_before_it_expires():
    backend = FakeBackend(lambda _: RESPONSE, keep_lease=False)
    assert queue(backend).run(attempts(60), handle) == 4
    assert backend.requests and backend.sent_at[-1] + 70 < 300


@pytest.mark.parametrize("extra", [{"modelId": "amazon.nova-pro-v1:0"}, {"guardrailConfig": {}}])
def test_another_model_or_field_is_refused_before_it_is_counted(extra):
    backend = FakeBackend(lambda _: RESPONSE)
    code = queue(backend).run(attempts(1), lambda a, call: [call(messages=MESSAGE, **extra) and row()])
    assert (code, backend.requests, backend.budget["calls"]) == (2, [], 0)


def test_the_right_model_may_be_named():
    backend = FakeBackend(lambda _: RESPONSE)

    def named(attempt, call):
        call(messages=MESSAGE, modelId="amazon.nova-lite-v1:0")
        return [row()]

    assert queue(backend).run(attempts(1), named) == 0
    assert backend.requests[0]["modelId"] == "amazon.nova-lite-v1:0"


# Rows and storage


def test_rows_fit_the_shared_schemas():
    schema = {
        name: Draft202012Validator(json.loads((BRIEF / "contracts" / f"{name}.schema.json").read_text("utf-8")))
        for name in ("eval-result-v1", "predictions-v1")
    }
    prediction = {"arm": "llm", "split": "test", "pred": "crash_loop", "p": None, "p_max": None}

    def both(attempt, call):
        call(messages=MESSAGE)
        return [row("llm"), prediction]

    backend = FakeBackend(lambda _: RESPONSE, run_id="b17-20270113T220000Z-5e6f7a8b")
    work = [Attempt("50b94e51fabf4f25", 1, ("llm",), {"taskset_sha256": "b" * 64})]
    seen = []
    assert queue(backend, suite="b17-scoreboard").run(work, both, lambda rows: seen.append(rows)) == 0
    result, predicted = result_rows(backend)
    schema["eval-result-v1"].validate(result)
    schema["predictions-v1"].validate(predicted)
    assert result["plan_sha256"] == PLAN and result["source"] == "measured" and result["taskset_sha256"] == "b" * 64
    assert seen == [[result]]  # the stop rule sees result rows only
    # The field lists of the module are those of the schemas.
    assert set(row_rules.EVAL_RESULT) == set(schema["eval-result-v1"].schema["properties"])
    assert set(row_rules.PREDICTION) == set(schema["predictions-v1"].schema["properties"])


@pytest.mark.parametrize(
    "bad",
    [
        {"answer": "text"},
        {"outcome": "maybe"},
        {"is_correct": False},
        {"cost_usd": 0.1},
        {"latency_ms": float("nan")},
        {"input_tokens": True},
        {"plan_sha256": "b" * 64},
        {"arm": "arn:aws:iam::<ACCT>:role/x"},
    ],
)
def test_a_bad_row_is_refused_and_nothing_is_stored(bad, capsys):
    backend = FakeBackend(lambda _: RESPONSE)
    arm = bad.get("arm", "A")
    assert queue(backend).run(attempts(1, (arm,)), lambda a, call: [row(**bad)]) == 2
    assert backend.list_names("attempts/") == []
    assert "maybe" not in capsys.readouterr().err


def test_no_prompt_or_answer_reaches_the_store_or_the_log(capsys):
    answer = {"output": {"message": {"content": [{"text": "SECRET-ANSWER"}]}}}
    backend = FakeBackend(lambda _: answer)

    def broken(attempt, call):
        text = call(messages=MESSAGE)["output"]["message"]["content"][0]["text"]
        if attempt.task_id == "task-1":
            raise ValueError(text)
        return [row()]

    assert queue(backend).run(attempts(2), broken) == 1
    everything = capsys.readouterr().err + b"".join(backend.store.values()).decode() + " ".join(backend.store)
    assert "SECRET" not in everything
    assert "ValueError in test_evalqueue_queue.py" in everything


def test_object_names_say_nothing_about_the_task():
    backend = FakeBackend(lambda _: RESPONSE)
    queue(backend).run(attempts(2), handle)
    names = backend.list_names("attempts/")
    assert len(names) == 2 and not any("task" in name for name in names)


def test_only_a_probe_stores_details():
    probe = queue(FakeBackend(lambda _: RESPONSE), suite="b16-probe")
    probe.save_detail("answer", {"response": 1, "ResponseMetadata": {"RequestId": "x"}})
    assert "ResponseMetadata" not in probe.backend.store["detail/answer.json"].decode()
    assert probe.run([Attempt("probe-1", 1, ("probe",))], lambda a, call: []) == 0
    with pytest.raises(Refused):
        probe.save_detail("role", {"x": "arn:aws:iam::<ACCT>:role/x"})
    with pytest.raises(Refused):
        queue(FakeBackend(lambda _: RESPONSE)).save_detail("answer", {})


# Resume and stop rule


def stop_after_seven_wins(rows):
    return sum(r["is_correct"] for r in rows if r["arm"] == "B") >= 7


def graded(attempt, call):
    call(messages=MESSAGE)
    call(messages=MESSAGE)
    good = int(attempt.task_id.split("-")[1]) % 2 == 0
    return [row("A"), row("B", is_correct=good, outcome="correct" if good else "wrong")]


@pytest.mark.parametrize("cut", [1, 5, 12])
def test_an_interrupted_run_stops_where_an_uninterrupted_one_does(cut):
    work = attempts(40, ("A", "B"))
    whole = FakeBackend(lambda _: RESPONSE)
    assert queue(whole, 2).run(work, graded, stop_after_seven_wins) == 0

    def crash(attempt, call):
        if attempt.task_id == f"task-{cut}":
            raise RuntimeError
        return graded(attempt, call)

    first = FakeBackend(lambda _: RESPONSE)
    assert queue(first, 2).run(work, crash, stop_after_seven_wins) == 1
    second = FakeBackend(lambda _: RESPONSE, store=first.store, budget=first.budget)
    assert queue(second, 2, resume=True).run(work, graded, stop_after_seven_wins) == 0
    assert set(second.store) == set(whole.store)
    assert json.loads(second.store["finished.json"]) == json.loads(whole.store["finished.json"])
    assert len(whole.list_names("attempts/")) == 13

    third = FakeBackend(lambda _: RESPONSE, store=first.store, budget=first.budget)
    assert queue(third, 2, resume=True).run(work, graded, stop_after_seven_wins) == 0
    assert third.requests == []


def test_a_run_id_is_used_once_and_resume_needs_a_first_start():
    backend = FakeBackend(lambda _: RESPONSE)
    assert queue(backend, resume=True).run(attempts(1), handle) == 2
    assert queue(backend).run(attempts(1), handle) == 0
    assert queue(backend).run(attempts(1), handle) == 2


def test_a_resume_with_other_tasks_is_refused():
    backend = FakeBackend(lambda _: RESPONSE)
    assert queue(backend).run(attempts(3), handle) == 0
    assert queue(backend, resume=True).run(attempts(2), handle) == 2


def test_two_attempts_for_one_row_are_refused():
    backend = FakeBackend(lambda _: RESPONSE)
    double = [Attempt("t", 1, ("A",)), Attempt("t", 1, ("A", "B"))]
    assert queue(backend).run(double, handle) == 2
    assert queue(backend).run([Attempt("t", 1, ("A",)), Attempt("t", 2, ("A",))], handle) == 0


@pytest.mark.parametrize(
    ("suite", "plan", "config"), [("b17-ab", PLAN, CONFIG), ("b16-ab", "x", CONFIG), ("b16-ab", PLAN, "")]
)
def test_wrong_names_and_hashes_are_refused(suite, plan, config):
    with pytest.raises(Refused):
        Queue(suite, FakeBackend(lambda _: RESPONSE), plan, config)


def test_cost_of_the_example_in_the_interfaces():
    assert nova_lite_cost(2500, 250) == "0.000228"
