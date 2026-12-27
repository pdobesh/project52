"""The suite against the stand-in of evalqueue: resume, restarts, caps, exit codes and the checks before a
call. No AWS, no model, no program is executed.
"""

import hashlib
import json
import subprocess

import pytest

from agent_fakes import BRIEF, CONFIG, PACKAGE, Executor, analyst, declare, label, run_code, submit, task
from b20_agent import view
from b20_agent.analyst import AnalystUnavailable
from evalqueue import Queue
from evalqueue.fake import FakeBackend
from evals import run_suite

IDS = ("1111111111111111", "2222222222222222")
RUN_ID = "b20-20270113T220000Z-5e6f7a8b"


def write_taskset(folder, family="confounding"):
    folder.mkdir(parents=True, exist_ok=True)
    tasks, labels, sums = [], [], {}
    for number, question_id in enumerate(IDS):
        row = task(question_id, f"aaaaaaaaaaaaaaa{number}")
        data = b"visit_id,plan,score\nv1,a,4\nv2,a,5\nv3,b,6\n"
        path = folder / row["tables"][0]["path"]
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        sums[row["tables"][0]["path"]] = hashlib.sha256(data).hexdigest()
        tasks.append(row)
        labels.append(label(question_id, family))
    for name, items in (("tasks.ndjson", tasks), ("labels.ndjson", labels)):
        data = "".join(json.dumps(item) + "\n" for item in items).encode()
        (folder / name).write_bytes(data)
        sums[name] = hashlib.sha256(data).hexdigest()
    (folder / "SHA256SUMS").write_bytes("".join(f"{d}  {n}\n" for n, d in sorted(sums.items())).encode())
    return folder


def respond(request):
    """A model that declares, runs once and submits that run."""
    offered = [t["toolSpec"]["name"] for t in request["toolConfig"]["tools"]]
    if offered == ["declare_analysis"]:
        return declare()
    ran = any(b.get("toolUse", {}).get("name") == "run_code"
              for m in request["messages"] if m["role"] == "assistant" for b in m["content"])
    return submit(run_no=1) if ran else run_code()


@pytest.fixture
def world(tmp_path, monkeypatch):
    from evals import agent_wiring

    monkeypatch.setattr(agent_wiring, "_verify",
                        lambda s, launcher, mode: {"verdict": "pass", "findings": [], "n_runs": 0})
    taskset = run_suite.load_taskset(write_taskset(tmp_path / "set"), None)
    return taskset, tmp_path


def start(taskset, tmp_path, *, trials=2, cap=1800, resume=False, executor=None, responses=respond,
          config_hash="c" * 64, plan="d" * 64, store=None, budget=None, **backend):
    fake = FakeBackend(responses, run_id=RUN_ID, store=store, budget=budget, **backend)
    queue = Queue("b20-agent-smoke", fake, plan, config_hash, 6, resume=resume)
    suite = run_suite.Suite(queue, analyst(executor or Executor()), taskset, CONFIG, cap,
                            tmp_path / "detail.ndjson")
    return suite, fake, run_suite.attempts_for(taskset, trials)


def stored_rows(fake):
    return [json.loads(line) for name, body in fake.store.items() if name.startswith("attempts/")
            for line in body.decode().splitlines()]


def test_a_full_run_stores_two_rows_per_attempt(world):
    suite, fake, attempts = start(*world)
    assert suite.run(attempts) == 0
    found = stored_rows(fake)
    assert len(found) == 8 and len(fake.requests) == 12
    assert {r["arm"] for r in found} == {"agent_first", "agent_verified"}
    assert all(r["outcome"] == "correct" and r["taskset_sha256"] == world[0]["sha256"] for r in found)
    assert [a.trial_no for a in attempts] == [1, 1, 2, 2]
    gate = run_suite.smoke_gate(suite.details, len(attempts), 0)
    assert gate["go"] and gate["accepted_submissions"] == 4


def test_nothing_of_a_question_or_an_answer_is_printed_or_stored_in_the_detail(world, capsys):
    suite, fake, attempts = start(*world)
    suite.run(attempts)
    printed = capsys.readouterr()
    text = printed.out + printed.err + (world[1] / "detail.ndjson").read_text("utf-8")
    for word in ("mean score", "b20_rt", "confounding", "correct"):
        assert word not in text
    assert "correct" not in printed.out


def test_the_gate_stops_only_without_any_accepted_submission(world):
    detail = {"n_calls": 2, "accepted_submissions": 0, "declared": True, "ok_runs": 0}
    assert run_suite.smoke_gate([detail] * 28, 28, 0)["go"] is False
    one = [detail] * 27 + [{**detail, "accepted_submissions": 1, "ok_runs": 1}]
    assert run_suite.smoke_gate(one, 28, 0)["go"] is True


def test_the_queue_refuses_a_seventh_call_on_its_own(world):
    taskset, tmp_path = world
    suite, fake, attempts = start(taskset, tmp_path, trials=1)

    def seven(attempt, call):
        for _ in range(7):
            call(messages=[{"role": "user", "content": [{"text": "x"}]}], toolConfig={"tools": [
                {"toolSpec": {"name": "declare_analysis"}}]})

    assert suite.queue.run(attempts, seven) == 2
    assert len(fake.requests) == 6


def test_time_up_gives_75_and_resume_repeats_nothing(world):
    taskset, tmp_path = world
    store, budget = {}, {"calls": 0}

    def slow(request):
        fake.clock.advance(120)
        return respond(request)

    suite, fake, attempts = start(taskset, tmp_path, responses=slow, store=store, budget=budget, minutes=25)
    assert suite.run(attempts) == 75
    finished = len(stored_rows(fake))
    assert 0 < finished < 8 and budget["calls"] == finished // 2 * 3

    suite, again, attempts = start(taskset, tmp_path, store=store, budget=budget, resume=True)
    assert suite.run(attempts) == 0
    assert len(stored_rows(again)) == 8 and budget["calls"] == 12


def test_the_suite_cap_holds_over_a_resume(world):
    taskset, tmp_path = world
    store, budget = {}, {"calls": 100}  # calls of earlier runs of the brief do not count

    def slow(request):
        fake.clock.advance(120)
        return respond(request)

    suite, fake, attempts = start(taskset, tmp_path, responses=slow, store=store, budget=budget, minutes=25,
                                  cap=12)
    assert suite.run(attempts) == 75
    used = budget["calls"] - 100
    assert 0 < used < 12
    suite, _, attempts = start(taskset, tmp_path, store=store, budget=budget, resume=True, cap=12)
    assert suite.calls == used
    assert suite.run(attempts) != 0 and budget["calls"] - 100 <= 12


def test_the_smoke_gate_of_a_resumed_run_counts_the_attempts_of_the_earlier_job(world):
    taskset, tmp_path = world
    store, budget = {}, {"calls": 0}

    def slow(request):
        fake.clock.advance(120)
        return respond(request)

    suite, fake, attempts = start(taskset, tmp_path, responses=slow, store=store, budget=budget, minutes=25)
    assert suite.run(attempts) == 75
    suite, _, attempts = start(taskset, tmp_path, store=store, budget=budget, resume=True)
    earlier = run_suite.stored_first_rows(suite.queue, attempts)
    code = suite.run(attempts)
    gate = run_suite.smoke_gate(suite.details, len(attempts), code, earlier)
    assert 0 < gate["from_an_earlier_job"] < 4 and len(suite.details) + len(earlier) == 4
    assert gate["complete"] and gate["go"] and gate["accepted_submissions"] == 4


def test_resume_refuses_another_configuration_or_plan(world):
    store, budget = {}, {"calls": 0}
    suite, _, attempts = start(*world, store=store, budget=budget)
    suite.run(attempts)
    for change in ({"config_hash": "e" * 64}, {"plan": "f" * 64}):
        suite, fake, attempts = start(*world, store=store, budget=budget, resume=True, **change)
        assert suite.run(attempts) == 2 and fake.requests == []


def test_a_lost_connection_discards_the_attempt_and_starts_it_again(world):
    executor = Executor()
    executor.broken = [AnalystUnavailable("ConnectionError")]
    suite, fake, attempts = start(*world, executor=executor)
    assert suite.run(attempts) == 0
    assert len(stored_rows(fake)) == 8
    assert len(fake.requests) == 14  # two calls of the discarded attempt stay counted
    lost = [d for d in suite.details if "discarded" in d]
    assert [d["discarded"] for d in lost] == ["AnalystUnavailable"]
    assert (lost[0]["input_tokens"], lost[0]["output_tokens"]) == (2000, 200)  # paid, though no row holds them


def test_a_third_failure_ends_the_run(world):
    executor = Executor()
    executor.broken = [AnalystUnavailable("ConnectionError")] * 3
    suite, fake, attempts = start(*world, executor=executor)
    assert suite.run(attempts) == 1
    assert stored_rows(fake) == [] and len(fake.requests) == 6


def test_a_failed_model_call_restarts_the_attempt(world):
    from evalqueue import ModelCallError

    failures = [ModelCallError("throttled")]

    def flaky(request):
        if failures:
            raise failures.pop()
        return respond(request)

    suite, fake, attempts = start(*world, responses=flaky)
    assert suite.run(attempts) == 0
    assert len(stored_rows(fake)) == 8 and len(fake.requests) == 13


def test_a_refusal_stops_the_whole_run(world):
    executor = Executor()
    executor.broken = [{"exit_status": "refused", "refusal_code": "switch_off"}]
    suite, fake, attempts = start(*world, executor=executor)
    assert suite.run(attempts) == 1
    assert len(executor.requests) == 1 and stored_rows(fake) == []


def test_the_cap_of_the_suite_and_of_the_brief(world):
    suite, fake, attempts = start(*world, cap=10)
    assert suite.run(attempts) == 3 and len(fake.requests) <= 10
    suite, fake, attempts = start(*world, budget={"calls": 3598})
    assert suite.run(attempts) == 3 and fake.requests == []


def test_a_rate_family_without_fresh_sets_is_marked(tmp_path, world):
    taskset = run_suite.load_taskset(write_taskset(tmp_path / "rate", "multiple_testing"), None)
    suite, fake, attempts = start(taskset, tmp_path, trials=1)
    assert suite.run(attempts) == 0
    assert all(d["fresh_not_run"] for d in suite.details)


def test_fresh_sets_are_run_through_the_analyst_with_the_same_declaration(tmp_path, world):
    taskset = run_suite.load_taskset(write_taskset(tmp_path / "rate", "multiple_testing"), None)
    for row in taskset["tasks"]:
        row["answer_spec"]["needs_finding"] = True
    for row in taskset["labels"].values():
        row["expected_finding"] = False
    taskset["fresh_labels"] = [
        {"question_id": q, "table_set_id": f"{q[:14]}{k:02d}", "position": k + 1, "expected_finding": False}
        for q in IDS for k in range(20)]

    class WithFinding(Executor):
        def __call__(self, request):
            out = super().__call__(request)
            out["result_vars"]["finding"] = False
            return out

    executor = WithFinding()
    suite, _, attempts = start(taskset, tmp_path, trials=1, executor=executor)
    assert suite.run(attempts[:2]) == 0
    fresh = [r for r in executor.requests if r["table_set_id"].startswith(IDS[0][:14])]
    assert len(fresh) == 17  # economy: the rule of 4 of 20 is settled at the 17th run
    assert {r["contract_sha256"] for r in executor.requests} == {executor.requests[0]["contract_sha256"]}
    assert suite.details[0]["rate_first"] == {"n_run": 17, "n_findings": 0, "n_failures": 0}


# Before the first call

def test_a_changed_table_is_refused(tmp_path):
    folder = write_taskset(tmp_path / "set")
    next(folder.glob("data/*/visits.csv")).write_bytes(b"changed\n")
    with pytest.raises(run_suite.NotReady):
        run_suite.load_taskset(folder, None)


def test_freeze_prompt_and_configuration(tmp_path):
    packages = {"sandbox": PACKAGE, "analyst": "9" * 64}
    computed = run_suite.config_hash(CONFIG, "agent-smoke", "1" * 64, packages)
    freeze = {"prompt_sha256": view.prompt_sha256(), "package_sha256": packages,
              "config_hash": {"agent-smoke": computed}}
    path = tmp_path / "freeze.json"
    path.write_text(json.dumps(freeze), "utf-8")
    assert run_suite.check_freeze(path, CONFIG, "agent-smoke", "1" * 64) == (computed, packages)
    for config, digest in (({**CONFIG, "temperature": 0.4}, "1" * 64), (CONFIG, "2" * 64)):
        with pytest.raises(run_suite.NotReady):
            run_suite.check_freeze(path, config, "agent-smoke", digest)
    path.write_text(json.dumps({**freeze, "prompt_sha256": "0" * 64}), "utf-8")
    with pytest.raises(run_suite.NotReady):
        run_suite.check_freeze(path, CONFIG, "agent-smoke", "1" * 64)


def test_without_a_freeze_nothing_is_called(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(run_suite, "FREEZE_PATH", tmp_path / "missing.json")
    monkeypatch.setattr(run_suite, "load_taskset", lambda *_: {"tasks": [None] * 28, "sha256": "1" * 64})
    assert run_suite.main(["agent-smoke", "--dry-run"]) == 2
    assert "not frozen" in capsys.readouterr().err


def test_the_start_script_is_lf_and_runs_the_suite():
    script = (BRIEF / "evals" / "run_live.sh").read_bytes()
    assert b"\r" not in script and b"-m evals.run_suite" in script


def test_the_written_freeze_passes_its_own_check(tmp_path):
    from evals import freeze_agent

    packages = {"sandbox": PACKAGE, "analyst": "9" * 64}
    path = tmp_path / "freeze.json"
    path.write_text(json.dumps(freeze_agent.freeze(CONFIG, {"agent-smoke": "1" * 64}, packages, "abc1234")),
                    "utf-8")
    assert run_suite.check_freeze(path, CONFIG, "agent-smoke", "1" * 64)[1] == packages


# The plan and its tag

PLAN = run_suite.PLAN_PATH


def fake_git(tagged: str | None):
    def git(*args):
        if tagged is None:
            raise subprocess.CalledProcessError(128, "git")
        return tagged if args[0] == "show" else ""
    return git


def test_the_tag_must_exist_and_name_the_same_plan():
    text = PLAN.read_text("utf-8")
    plan = run_suite.check_tag(PLAN, git=fake_git(text))
    assert plan["tag"] == "plan-b20-v1"
    for tagged, words in ((None, "is missing"), (text.replace("alpha: \"0.05\"", "alpha: \"0.10\""), "differs")):
        with pytest.raises(run_suite.NotReady, match=words):
            run_suite.check_tag(PLAN, git=fake_git(tagged))


def test_an_unfilled_field_is_refused(tmp_path):
    path = tmp_path / "analysis-plan-v1.yaml"
    path.write_text(PLAN.read_text("utf-8").replace("source: measured", "source: TO_FILL later"), "utf-8")
    with pytest.raises(run_suite.NotReady, match="not filled: source"):
        run_suite.check_tag(path, git=fake_git(path.read_text("utf-8")))


def test_the_contrast_refuses_a_plan_that_differs_from_the_files():
    plan = run_suite.check_tag(PLAN, git=fake_git(PLAN.read_text("utf-8")))
    taskset = run_suite.file_sha256(BRIEF / CONFIG["suites"]["agent-contrast"]["taskset"] / "SHA256SUMS")
    run_suite.check_plan_inputs(plan, CONFIG, "agent-contrast", taskset)
    for name, change in (("inputs.taskset_sha256", {"taskset": "1" * 64}),
                         ("agent.inference", {"config": {**CONFIG, "temperature": 0.4}}),
                         ("analyses.contrast.trials", {"config": {**CONFIG, "suites": {"agent-contrast": {
                             **CONFIG["suites"]["agent-contrast"], "trials": 1}}}})):
        with pytest.raises(run_suite.NotReady, match=name):
            run_suite.check_plan_inputs(plan, change.get("config", CONFIG), "agent-contrast",
                                        change.get("taskset", taskset))
    wrong = {**plan, "code": {**plan["code"], "grader_tree_sha256": "0" * 64}}
    with pytest.raises(run_suite.NotReady, match="code.grader_tree_sha256"):
        run_suite.check_plan_inputs(wrong, CONFIG, "agent-contrast", taskset)


def test_the_side_records_are_kept_with_the_run(world):
    suite, fake, attempts = start(*world)
    assert suite.run(attempts) == 0
    kept = [json.loads(body) for name, body in fake.store.items() if name.startswith("side/")]
    assert len(kept) == len(attempts) and {d["run_id"] for d in kept} == {RUN_ID}
