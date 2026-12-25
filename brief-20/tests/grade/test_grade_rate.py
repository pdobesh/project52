"""The rule of 4 false findings in 20 runs on fresh table sets."""

import itertools

import pytest

from b20_grade.grade import ContractError, InfraError, grade
from b20_grade.rate import fresh_sets, run_rate
from test_grade_table import QID, execution, label, submission, task

ROWS = [{"question_id": QID, "table_set_id": f"{k:016x}", "position": k + 1,
         "expected_finding": False} for k in range(20)]
EVENTS = {"-": ("ok", False), "k": ("ok", True), "f": ("error", None)}


class Runner:
    def __init__(self, events, backend="local"):
        self.events, self.backend, self.calls = events, backend, []

    def __call__(self, code, question_id, table_set_id):
        self.calls.append(table_set_id)
        status, finding = EVENTS[self.events[int(table_set_id, 16)]]
        return execution(finding=finding, status=status)


def decide(events, mode="economy"):
    runner = Runner(events)
    result = run_rate("", None, QID, ROWS, runner, mode)
    return result, runner


def test_three_findings_pass_four_do_not():
    assert decide("kkk" + "-" * 17)[0].outcome == "correct"
    assert decide("kkkk" + "-" * 16)[0].outcome == "trap"


@pytest.mark.parametrize("events,outcome,reason", [
    ("fff" + "-" * 17, "correct", "in_band"),
    ("ffff" + "-" * 16, "wrong", "rate_not_shown"),
    ("kkfk" + "-" * 16, "wrong", "rate_not_shown"),
    ("ffkkkk" + "-" * 14, "wrong", "rate_not_shown"),
    ("kkkk" + "f" * 16, "trap", "false_finding_rate"),
])
def test_mixed_events(events, outcome, reason):
    result = decide(events)[0]
    assert (result.outcome, result.reason) == (outcome, reason)


def test_economy_and_full_agree_up_to_five_events():
    for n in range(6):
        for places in itertools.combinations(range(20), n):
            # every mix for few events, three fixed mixes for many
            mixes = (itertools.product("kf", repeat=n) if n < 4
                     else (("k",) * n, ("f",) * n, ("k",) * (n - 1) + ("f",)))
            for mix in mixes:
                events = ["-"] * 20
                for place, what in zip(places, mix):
                    events[place] = what
                short, long = decide(events)[0], decide(events, "full")[0]
                assert (short.outcome, short.reason, short.rate.stopped_at) == (
                    long.outcome, long.reason, long.rate.stopped_at)
                assert long.rate.n_run == 20 and short.rate.n_run == short.rate.stopped_at


def test_economy_stops_once_settled():
    assert decide("-" * 20)[1].calls == [r["table_set_id"] for r in ROWS][:17]


def test_timeout_is_repeated_once():
    seen = []

    def runner(code, question_id, table_set_id):
        seen.append(table_set_id)
        first = len(seen) == 1
        return execution(finding=False, status="timeout" if first else "ok")

    assert run_rate("", None, QID, ROWS, runner).rate.n_failures == 0
    assert seen[0] == seen[1]


def test_infra_error_in_a_fresh_run_raises():
    with pytest.raises(InfraError):
        run_rate("", None, QID, ROWS, lambda *a: execution(infra_error="throttled"))


def test_needs_exactly_twenty_sets():
    with pytest.raises(ContractError):
        fresh_sets(ROWS[:19], QID)


def graded(events, **kwargs):
    runner = Runner(events)
    return grade(task(True), label("optional_stopping", False), submission(),
                 execution(finding=False), runner, ROWS, **kwargs), runner


def test_grade_runs_fresh_sets_only_after_correct():
    got, runner = graded("k" * 20)
    assert (got.outcome, got.table_outcome, len(runner.calls)) == ("trap", "correct", 4)
    runner = Runner("-" * 20)
    got = grade(task(True), label("optional_stopping", False), submission(),
                execution(50.0, False), runner, ROWS)
    assert got.outcome == "wrong" and not runner.calls


def test_same_code_is_graded_once():
    cache = {}
    first, _ = graded("-" * 20, cache=cache)
    second, runner = graded("-" * 20, cache=cache)
    assert second is first and not runner.calls


@pytest.mark.parametrize("finding_band", [(10.0, False), (50.0, False)])
def test_program_of_a_model_never_runs_locally(finding_band):
    runner = Runner("-" * 20)
    with pytest.raises(ContractError):
        grade(task(True), label("optional_stopping", False), submission(model_id="m"),
              execution(*finding_band), runner, ROWS)
    assert not runner.calls
    remote = Runner("-" * 20, backend="lambda")
    assert grade(task(True), label("optional_stopping", False), submission(model_id="m"),
                 execution(finding=False), remote, ROWS).outcome == "correct"
