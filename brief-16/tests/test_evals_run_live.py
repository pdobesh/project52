import json

import jsonschema
import pytest

from analysis.planned import analyse_ab
from evalqueue import EXIT_AGAIN, EXIT_REFUSED, ModelCallError
from evalqueue.fake import FakeBackend
from evals import baseline, dry_run, prompting, run_live
from evals.grading import Grader, grade_response, load_tasks
from plan.planfile import ROOT, load_plan, plan_sha256, planned_order

SCHEMA = json.loads((ROOT / "contracts" / "eval-result-v1.schema.json").read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def world(tmp_path_factory):
    folder = dry_run.write_taskset(tmp_path_factory.mktemp("set"))
    plan = dry_run.filled_plan(folder)
    return plan, folder, planned_order(plan, load_tasks(folder, "test"))


def run(suite, world, backend, resume=False):
    plan, folder, _ = world
    return run_live.run_suite(suite, plan, folder, dry_run.opener(backend, resume))


def is_b(request):
    return prompting.BLOCK_START in request["messages"][0]["content"][0]["text"]


@pytest.mark.parametrize("suite", ["pilot", "ab", "aa"])
def test_a_measured_suite_refuses_an_unfilled_plan(world, suite):
    _, folder, order = world
    plan = dry_run.filled_plan(folder)
    plan["taskset"]["taskset_sha256"] = "TO_FILL after the freeze"
    backend = FakeBackend(dry_run.fake_model())
    assert run(suite, (plan, folder, order), backend) == EXIT_REFUSED
    assert backend.requests == [] and backend.store == {}


@pytest.mark.parametrize("suite", ["pilot", "ab", "aa"])
def test_a_measured_suite_refuses_another_rule_set(world, suite):
    _, folder, order = world
    plan = dry_run.filled_plan(folder)
    plan["baseline"]["rules_sha256"] = "0" * 64
    backend = FakeBackend(dry_run.fake_model())
    assert run(suite, (plan, folder, order), backend) == EXIT_REFUSED
    assert backend.requests == [] and backend.store == {}


def test_a_measured_suite_refuses_another_task_set(world, tmp_path):
    other = dry_run.write_taskset(tmp_path, 1, 3)
    backend = FakeBackend(dry_run.fake_model())
    assert run("ab", (world[0], other, []), backend) == EXIT_REFUSED
    assert backend.requests == []


@pytest.mark.parametrize("suite, calls, rows", [("pilot", 360, 360), ("aa", 400, 400)])
def test_full_suites(world, suite, calls, rows):
    backend = FakeBackend(dry_run.fake_model())
    assert run(suite, world, backend) == 0
    stored = dry_run.stored_rows(backend)
    assert (backend.budget["calls"], len(stored)) == (calls, rows)
    assert {r["plan_sha256"] for r in stored} == {plan_sha256(world[0])}
    assert {r["suite_id"] for r in stored} == {f"b16-{suite}"}
    for row in stored[:20]:
        jsonschema.validate(row, SCHEMA)
    if suite == "aa":
        assert not any(is_b(r) for r in backend.requests)
        half = len(backend.requests) // 2
        assert backend.requests[:half] == backend.requests[half:]


def test_ab_asks_in_the_planned_order_and_alternates_the_first_arm(world):
    plan, folder, order = world
    backend = FakeBackend(dry_run.fake_model(60, 60))
    assert run("ab", world, backend) == 0
    tasks = load_tasks(folder, "test")
    for position in range(4):
        pair = backend.requests[2 * position: 2 * position + 2]
        assert [is_b(r) for r in pair] == ([False, True] if position % 2 == 0 else [True, False])
        line = prompting.task_json(tasks[order[position]])
        assert all(line in r["messages"][0]["content"][0]["text"] for r in pair)
    assert all(r["inferenceConfig"] == plan["model"]["inference"] for r in backend.requests)


def test_ab_stops_by_the_rule_and_resume_gives_the_same_numbers(world):
    plan, _, order = world
    whole = FakeBackend(dry_run.fake_model())
    assert run("ab", world, whole) == 0
    expected = analyse_ab(plan, dry_run.stored_rows(whole), order)
    used = expected["primary"]["tasks_used"]
    assert expected["primary"]["decision"] == "B" and used < 200
    assert whole.budget["calls"] == 2 * used and expected["rows_after_the_stop"] == 0

    # Interrupted by the time of the job, with a resume until it is done.
    store, budget, codes = {}, {"calls": 0}, []
    while not codes or codes[-1] == EXIT_AGAIN:
        part = FakeBackend(dry_run.fake_model(), store=store, budget=budget, minutes=8)
        codes.append(run("ab", world, part, resume=bool(codes)))
        assert len(codes) < 50
    assert codes[-1] == 0 and len(codes) > 2
    assert budget["calls"] == whole.budget["calls"]
    assert analyse_ab(plan, dry_run.stored_rows(part), order) == expected


def test_a_failed_call_leaves_no_half_pair(world):
    calls = {"n": 0}
    good = dry_run.fake_model()

    def failing(request):
        calls["n"] += 1
        if calls["n"] == 6:
            raise ModelCallError("made-up failure")
        return good(request)

    store, budget = {}, {"calls": 0}
    first = FakeBackend(failing, store=store, budget=budget)
    assert run("ab", world, first) not in (0, EXIT_AGAIN)
    assert len(dry_run.stored_rows(first)) == 4
    second = FakeBackend(good, store=store, budget=budget)
    assert run("ab", world, second, resume=True) == 0
    whole = FakeBackend(good)
    run("ab", world, whole)
    assert budget["calls"] == whole.budget["calls"] + 2
    plan, _, order = world
    assert (analyse_ab(plan, dry_run.stored_rows(second), order)["primary"]
            == analyse_ab(plan, dry_run.stored_rows(whole), order)["primary"])


def test_probe_makes_four_calls_and_no_rows_also_with_the_draft_plan():
    good = dry_run.fake_model()

    def respond(request):
        if "additionalModelRequestFields" in request:
            raise ModelCallError("model call: ValidationException")
        return {**good(request), "ResponseMetadata": {"RequestId": "x"}}

    backend = FakeBackend(respond)
    assert run_live.run_suite("probe", load_plan(), ROOT / "no-such-folder", dry_run.opener(backend)) == 0
    assert backend.budget["calls"] == 4 and dry_run.stored_rows(backend) == []
    details = {n: json.loads(backend.get(n)) for n in backend.list_names("detail/")}
    assert set(details) == {f"detail/{n}.json" for n in ("answer", "logprobs", "tool-forced", "tool-free")}
    assert "error" in details["detail/logprobs.json"]
    assert "ResponseMetadata" not in details["detail/answer.json"]["response"]
    forced = details["detail/tool-forced.json"]["request"]["toolConfig"]
    assert forced["toolChoice"] == {"tool": {"name": "report_fault"}}
    enum = forced["tools"][0]["toolSpec"]["inputSchema"]["json"]["properties"]["fault_class"]["enum"]
    assert enum == list(prompting.CLASSES)


def test_probe_does_not_keep_a_throttle_as_its_answer_and_a_resume_asks_again():
    good, throttled = dry_run.fake_model(), [True]

    def respond(request):
        if "additionalModelRequestFields" in request and throttled:
            throttled.pop()
            raise ModelCallError("model call: ThrottlingException: slow down")
        return good(request)

    store, budget, folder = {}, {"calls": 0}, ROOT / "no-such-folder"
    first = FakeBackend(respond, store=store, budget=budget)
    assert run_live.run_suite("probe", load_plan(), folder, dry_run.opener(first)) == 1
    assert first.list_names("detail/") == ["detail/answer.json"]
    second = FakeBackend(respond, store=store, budget=budget)
    assert run_live.run_suite("probe", load_plan(), folder, dry_run.opener(second, True)) == 0
    assert len(second.list_names("detail/")) == 4 and budget["calls"] == 5
    assert "response" in json.loads(second.get("detail/logprobs.json"))


@pytest.mark.parametrize("text, outcome, violation", [
    ("right", "correct", False), ("other", "wrong", False), ("fenced", "wrong", True), ("  ", "no_answer", True),
])
def test_grading(world, text, outcome, violation):
    plan, folder, order = world
    labels = [json.loads(x) for x in (folder / "labels.ndjson").read_text().splitlines()]
    label = next(r["label_observed"] for r in labels if r["task_id"] == order[0])
    other = next(c for c in prompting.CLASSES if c != label)
    answers = {"right": f'{{"fault_class": "{label}"}}', "other": f'{{"fault_class": "{other}"}}',
               "fenced": f'```{{"fault_class": "{label}"}}```'}
    response = {"output": {"message": {"content": [{"text": answers.get(text, text)}]}},
                "usage": {"inputTokens": 400, "outputTokens": 12}, "metrics": {"latencyMs": 300}}
    row = grade_response(Grader(folder, order), order[0], "A", response)
    assert (row["outcome"], row["violation"]) == (outcome, violation)
    assert row["is_correct"] == (outcome == "correct")
    assert label not in json.dumps(row)


def test_grader_refuses_changed_labels(tmp_path):
    folder = dry_run.write_taskset(tmp_path, 1, 3)
    tasks = load_tasks(folder, "test")
    Grader(folder, tasks)
    labels = folder / "labels.ndjson"
    labels.write_bytes(labels.read_bytes() + b"\n")
    with pytest.raises(ValueError, match="SHA256SUMS"):
        Grader(folder, tasks)


def test_baseline_rows_use_the_same_tasks_and_only_the_signals(world):
    plan, folder, order = world
    seen = []

    def predict(x):
        seen.append(set(x))
        return "queue_lag"

    rows = baseline.rule_rows(plan, folder, predict, "b16-20270113T220000Z-5e6f7a8b", "2027-01-13T22:00:00Z")
    assert [r["task_id"] for r in rows] == order
    assert all(s == {f"x_{i:02d}" for i in range(1, 11)} for s in seen)
    for row in rows:
        jsonschema.validate(row, SCHEMA)


def test_dry_run(capsys):
    assert dry_run.main() == 0
    out = capsys.readouterr().out
    assert out.startswith("DRY RUN") and "probe: 4 calls, 0 rows" in out
