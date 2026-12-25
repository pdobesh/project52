import json

import pytest

from analysis import planned
from evals.sequential import MissingAnswer, replay
from evalstats import discordant_counts, e_value
from plan.planfile import ROOT, load_plan

SET = ROOT / "fixtures" / "labsim" / "v1" / "evalruns-v1"
SCENARIOS = [f"s{i:02d}" for i in range(1, 7)]


@pytest.fixture(scope="module")
def plan():
    return load_plan()


def simulated(key):
    rows = planned.read_rows(SET / "data" / f"{key}.ndjson")
    order = [t["task_id"] for t in planned.read_rows(SET / "tasks.ndjson") if t["split"] == key]
    return rows, order


@pytest.mark.parametrize("key", SCENARIOS)
def test_ab_on_the_simulated_set(plan, key):
    rows, order = simulated(key)
    result = planned.analyse_ab(plan, rows, order)
    primary = result["primary"]
    used = set(order[: primary["tasks_used"]])
    first = [r for r in rows if r["trial_no"] == 1 and r["task_id"] in used]
    assert (primary["b"], primary["c"]) == discordant_counts(first, "A", "B")
    assert primary["e_value"] == e_value(primary["b"], primary["c"])
    assert primary["decision"] in ("B", "no_difference", "no_decision")
    assert primary["decision"] != "no_decision" or primary["tasks_used"] == 200
    points = 100 * (primary["b"] - primary["c"]) / primary["tasks_used"]
    assert result["descriptive"]["difference_points"] == pytest.approx(points, abs=0.01)
    assert result["descriptive"]["label"].startswith("descriptive")
    assert result["source"] == "sim" and set(result["guard_metrics"]) == {"A", "B"}


def test_row_order_does_not_matter(plan):
    rows, order = simulated("s02")
    assert planned.analyse_ab(plan, rows[::-1], order) == planned.analyse_ab(plan, rows, order)


@pytest.mark.parametrize("key", SCENARIOS)
def test_pilot_on_the_simulated_set(plan, key):
    rows, order = simulated(key)
    result = planned.analyse_pilot(plan, rows)
    pairs = {}
    for r in rows:
        pairs.setdefault(r["task_id"], {"A": [], "B": []})[r["arm"]].append(r["is_correct"])
    brute = [sum(x != y for x in p["A"] for y in p["B"]) / 9 for p in pairs.values()]
    assert result["disagreement_share"] == pytest.approx(sum(brute) / len(brute), abs=1e-6)
    assert result["tasks"] == len(order)
    assert all(-0.5 <= arm["trial_correlation"] <= 1 for arm in result["arms"].values())


def test_aa_counts_tasks_that_differ(plan):
    rows, order = simulated("s01")
    result = planned.analyse_aa(plan, rows, order)
    a = {(r["task_id"], r["trial_no"]): r["is_correct"] for r in rows if r["arm"] == "A"}
    assert result["disagreement"]["tasks_that_differ"] == sum(a[t, 1] != a[t, 2] for t in order)


def measured(plan, rows, **changes):
    fields = {"source": "measured", "suite_id": "b16-ab", "plan_sha256": planned.plan_sha256(plan),
              "taskset_sha256": plan["taskset"]["taskset_sha256"], "config_hash": "c0ffee11", **changes}
    return [{**r, **fields} for r in rows]


def test_rows_of_another_plan_are_refused(plan):
    rows, order = simulated("s02")
    assert planned.analyse_ab(plan, measured(plan, rows), order)["source"] == "measured"
    with pytest.raises(planned.PlanMismatch):
        planned.analyse_ab(plan, measured(plan, rows, plan_sha256="0" * 64), order)


def test_sources_are_never_compared(plan):
    rows, order = simulated("s02")
    other = [{**r, "arm": "rules"} for r in rows if r["arm"] == "A" and r["trial_no"] == 1]
    result = planned.analyse_ab(plan, rows, order, other)
    assert result["baseline"]["all_tasks"]["tasks"] == 200
    with pytest.raises(ValueError, match="sources"):
        planned.analyse_ab(plan, rows, order, measured(plan, other))
    with pytest.raises(ValueError, match="sources"):
        planned.analyse_ab(plan, rows[:-1] + measured(plan, rows[-1:]), order)


def rows_for(pairs):
    return [{"task_id": t, "arm": arm, "trial_no": 1, "is_correct": ok}
            for t, a, b in pairs for arm, ok in (("A", a), ("B", b))]


def test_replay_ignores_rows_after_the_stop():
    order = [f"t{i:03d}" for i in range(200)]
    rows = rows_for([(t, False, True) for t in order[:30]])
    result = replay(rows, order, 10)
    assert (result["tasks_used"], result["b"], result["c"], result["decision"]) == (10, 10, 0, "B")


def test_replay_of_an_unfinished_run_and_of_a_gap():
    order = [f"t{i:03d}" for i in range(200)]
    rows = rows_for([(t, i % 2 == 0, i % 2 == 1) for i, t in enumerate(order[:7])])
    result = replay(rows, order, 10)
    assert (result["tasks_used"], result["b"], result["c"], result["decision"]) == (7, 3, 4, "continue")
    with pytest.raises(MissingAnswer):
        replay(rows[:2] + rows[4:], order, 10)


def test_command_line_on_simulated_rows(tmp_path, capsys):
    args = ["ab", str(SET / "data" / "s02.ndjson"), "--tasks", str(SET / "tasks.ndjson")]
    assert planned.main(args) == 0
    shown = json.loads(capsys.readouterr().out)
    assert planned.main([*args, "--out", str(tmp_path / "r.json")]) == 0
    assert json.loads((tmp_path / "r.json").read_text()) == shown


def test_a_pilot_that_covers_only_part_of_the_split_is_refused(plan):
    rows, order = simulated("s01")
    assert planned.analyse_pilot(plan, rows, order)["tasks"] == len(order)
    part = [r for r in rows if r["task_id"] != order[0]]
    with pytest.raises(ValueError, match="planned tasks"):
        planned.analyse_pilot(plan, part, order)


def test_an_unfinished_run_is_not_labelled_as_an_early_stop(plan):
    order = [f"t{i:03d}" for i in range(200)]
    extra = {"source": "sim", "suite_id": "x", "violation": False, "outcome": "wrong",
             "input_tokens": 0, "output_tokens": 0}
    rows = [{**r, **extra} for r in rows_for([(t, True, True) for t in order[:7]])]
    result = planned.analyse_ab(plan, rows, order)
    assert result["primary"]["decision"] == "incomplete"
    assert result["descriptive"]["label"] == "descriptive, the run is not finished"
