import json
import runpy
from pathlib import Path

import numpy as np
import pytest

from sim import calibrations as cal
from sim import exact, run
from sim import scenarios as sc

SCRIPT = Path(__file__).resolve().parents[1] / "tools" / "planning_table.py"
TABLE = runpy.run_path(str(SCRIPT))
BRIEF, TARGET, render = TABLE["BRIEF"], TABLE["TARGET"], TABLE["render"]
SCENARIOS = {s.scenario_id: s for s in sc.SCENARIOS}


@pytest.fixture(scope="module")
def data():
    return run.build()


@pytest.fixture(scope="module")
def rows(data):
    return {(r["scenario_id"], r["cutoff_mode"]): r for r in data["rows"]}


def rate(row, field):
    return row[field] / row["runs"]


def test_seed_rule_matches_the_interfaces():
    seed = cal.seed_for(20270101, "triage", "triage-v1", "group", "0")
    assert seed == 6206899187888021546


def test_every_scenario_has_10000_runs(rows):
    assert len(rows) == 13
    assert {r["runs"] for r in rows.values()} == {10_000}


def test_the_procedure_keeps_the_target(rows):
    for key, row in rows.items():
        assert rate(row, "n_violation") <= sc.DELTA, key


def test_boundary_case_is_near_delta_but_below(rows):
    s = exact.boundary_scenario()
    value = exact.pass_probability(s.accuracy, s.auroc, s.n_tasks, s.x, sc.BOUNDARY_CUTOFF)
    assert value == pytest.approx(0.0430, abs=2e-4)
    assert rate(rows["s7", "fixed"], "n_violation") == pytest.approx(value, abs=0.009)


@pytest.mark.parametrize("n", [200, 800])
@pytest.mark.parametrize("index", range(6))
def test_no_cutoff_at_the_boundary_passes_too_often(n, index):
    accuracy = exact.boundary_accuracy(index, 0.85, 0.10)
    assert exact.pass_probability(accuracy, 0.85, n, 0.10, index) <= sc.DELTA


def test_a_wrong_delta_is_caught():
    result = cal.simulate(exact.boundary_scenario(), "fixed", runs=sc.BLOCK, delta=0.5)
    assert rate(result, "n_violation") > sc.DELTA


def test_negative_control_naive_tuning_fails_at_200_tasks(rows):
    assert rate(rows["s5", "fixed"], "n_naive_violation") == pytest.approx(0.22, abs=0.02)
    assert rate(rows["s5", "golden"], "n_naive_violation") == pytest.approx(0.245, abs=0.02)
    for mode in sc.MODES:
        assert rate(rows["s5", mode], "n_violation") == pytest.approx(0.005, abs=0.005)


def test_naive_tuning_at_800_tasks_matches_the_brief(rows):
    assert rate(rows["s1", "fixed"], "n_naive_violation") == pytest.approx(0.05, abs=0.01)


def test_positive_control_certifies(rows):
    for mode in sc.MODES:
        assert rows["s1", mode]["n_nothing"] <= 10
        assert rows["s1", mode]["share_mean"] == pytest.approx(0.77, abs=0.015)


def test_the_weak_llm_like_score_certifies_nothing(rows):
    for mode in sc.MODES:
        assert rate(rows["s6", mode], "n_nothing") == pytest.approx(0.975, abs=0.007)


def test_simulation_agrees_with_the_exact_value(rows):
    for s in sc.SCENARIOS:
        p = exact.nothing_certified(s)
        error = (p * (1 - p) / sc.RUNS) ** 0.5
        assert abs(rate(rows[s.scenario_id, "fixed"], "n_nothing") - p) <= 4 * error + 1e-4


def test_holdout_contradiction_is_rare(rows):
    for (scenario_id, _), row in rows.items():
        if scenario_id != sc.BOUNDARY_ID:
            assert rate(row, "n_contradicted") < 0.01


@pytest.mark.parametrize("scenario_id", ["s2", "s3", "s5"])
def test_table_lookup_agrees_with_the_certificate(scenario_id):
    from b18_certify.procedure import certify, count_passes, naive_choice

    s = SCENARIOS[scenario_id]
    scores, wrong, cutoffs = cal.simulate_block(cal.block_rng("test", "golden", 0), s, "golden", 60)
    m, k = cal.counts(scores, wrong, cutoffs)
    chosen = cal.certified_index(m, k, s.n_tasks, s.x)
    naive = cal.naive_index(m, k, s.x).tolist()
    assert len(set(chosen.tolist())) > 1
    ids = [f"{j:016x}" for j in range(s.n_tasks)]
    for i, j in enumerate(chosen.tolist()):
        run_scores = dict(zip(ids, scores[i].tolist()))
        run_wrong = dict(zip(ids, wrong[i].tolist()))
        run_cutoffs = cutoffs[i].tolist()
        naive_run = naive_choice(count_passes(run_scores, run_wrong, run_cutoffs), s.x)
        expected = run_cutoffs[naive[i]] if naive[i] >= 0 else None
        assert (naive_run and naive_run["cutoff"]) == expected
        result = certify(run_scores, run_wrong, run_cutoffs, x=s.x, delta=sc.DELTA)["chosen"]
        if j < 0:
            assert result is None
        else:
            assert (result["cutoff"], result["m"], result["k"]) == (cutoffs[i][j], m[i, j], k[i, j])


def test_facts_of_the_brief():
    assert [int(cal.max_errors(800, 0.10)[m]) for m in (0, 28, 29, 200, 500, 800)] == [
        -1, -1, 0, 12, 38, 65]
    assert [int(cal.max_errors(800, 0.05)[m]) for m in (58, 59)] == [-1, 0]


def test_contradiction_agrees_with_the_lower_bound():
    from b18_certify.stats import cp_bound

    smallest = cal.min_contradicting(1000, 0.10)
    for m in (5, 50, 400, 770):
        k = int(smallest[m])
        assert cp_bound(k, m, side="lower") > 0.10 >= cp_bound(k - 1, m, side="lower")


def test_naive_index():
    m = np.array([[10, 20, 30], [10, 20, 30], [0, 5, 9]])
    k = np.array([[1, 5, 3], [2, 5, 9], [0, 1, 1]])
    assert cal.naive_index(m, k, 0.10).tolist() == [2, -1, -1]


def test_committed_file_is_what_the_code_gives(data):
    assert run.OUTPUT.read_text(encoding="utf-8") == run.dump(data)


def test_planning_table(data, rows):
    for scenario_id, (share, nothing) in BRIEF.items():
        # s5 differs from the brief by more than simulation noise; the table prints both values.
        tolerance = 0.04 if scenario_id == "s5" else 0.02
        row = rows[scenario_id, "golden"]
        assert row["share_mean"] == pytest.approx(share, abs=tolerance)
        assert rate(row, "n_nothing") == pytest.approx(nothing, abs=tolerance)
    grid = [rows[s, "golden"]["grid_best_share"] for s in BRIEF]
    assert grid == [0.80, 0.65, 0.50, 0.20, 0.80]
    best = [rows[s, "golden"]["any_threshold_best_share"] for s in BRIEF]
    assert best == pytest.approx([0.904, 0.682, 0.640, 0.328, 0.904], abs=0.002)
    text = render(data)
    assert TARGET.read_text(encoding="utf-8") == text
    assert "Source: `sim`" in text


def test_planning_table_check_finds_an_edit(tmp_path, monkeypatch):
    main = TABLE["main"]
    assert main(["--check"]) == 0
    edited = tmp_path / "planning_table.md"
    edited.write_text(TARGET.read_text(encoding="utf-8").replace("0.7", "0.9", 1),
                      encoding="utf-8", newline="\n")
    monkeypatch.setitem(main.__globals__, "TARGET", edited)
    assert main(["--check"]) == 1


def test_planning_table_refuses_another_source():
    data = json.loads(run.OUTPUT.read_text(encoding="utf-8"))
    with pytest.raises(ValueError):
        render({**data, "source": "measured"})
