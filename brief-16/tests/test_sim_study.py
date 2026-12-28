"""Simulation study: grid, scoring against the scalar functions, restart, merge, and the 0.93 rule."""

import json
from pathlib import Path

import numpy as np
import pytest

import evalstats as es
from labsim.core import read_ndjson
from sim import grid, methods, rule, runner, table

COMMIT = "a" * 40
STAMP = {"grid": "small", "commit": COMMIT, "code_sha256": "0" * 64}


# Grid

def test_full_grid_has_the_approved_cells():
    cells = grid.full_grid()
    latent = [c for c in cells if c.model == grid.LATENT]
    assert len(latent) == 1152
    assert sum(c.diff == 0 for c in latent) == 360
    assert max(c.rate + c.diff for c in cells) == 95
    assert [sum(c.model == m for c in cells) for m in (grid.LOGISTIC, grid.MIXTURE)] == [4, 4]
    assert len({c.cell_id for c in cells}) == len(cells)
    assert grid.RUNS == {"small": 2_000, "full": 10_000}


def test_small_grid_is_part_of_the_full_grid():
    assert len(grid.small_grid()) == 8
    assert set(grid.small_grid()) <= set(grid.full_grid())


def test_cell_id_round_trip():
    assert all(grid.parse_cell(c.cell_id) == c for c in grid.full_grid())
    with pytest.raises(ValueError):
        grid.parse_cell("latent_normal-n30")


# Scoring

@pytest.mark.parametrize("cell", [
    grid.Cell(grid.LATENT, 30, 3, 60, 0, 50, 0),
    grid.Cell(grid.LATENT, 100, 1, 85, 10, 30, 20),
    grid.Cell(grid.LATENT, 60, 5, 30, 20, 70, 20),
    grid.Cell(grid.MIXTURE, 30, 3, 90, 0),
    grid.Cell(grid.LOGISTIC, 30, 3, 60, 0),
])
def test_block_counts_equal_a_plain_loop(cell):
    passed = grid.simulate_block(cell, 0, 40)
    truth_a, truth_b = cell.rates
    want = {name: {"yes": 0, "for_b": 0, "for_a": 0, "tasks": 0} for name in methods.METHODS}

    def interval(name, bounds, truth):
        want[name]["yes"] += bounds[0] <= truth <= bounds[1]

    def test(name, p, ahead):
        want[name]["for_b"] += p <= 0.05 and ahead > 0
        want[name]["for_a"] += p <= 0.05 and ahead < 0

    for a, b in passed:
        n, m = a.shape
        passes = a.sum(axis=1)
        diffs = [float(y.mean() - x.mean()) for x, y in zip(a, b)]
        pairs = [(bool(x[0]), bool(y[0])) for x, y in zip(a, b)]
        interval("clopper_pearson", es.cp_interval(sum(x for x, _ in pairs), n), truth_a)
        interval("t_interval", es.t_interval(a.mean(axis=1)), truth_a)
        interval("beta_binomial", es.beta_binomial_interval(passes, m), truth_a)
        interval("wilson_pooled", es.wilson_interval(int(passes.sum()), n * m), truth_a)
        interval("paired_t", es.t_interval(diffs), cell.diff / 100)
        ahead = int(b.sum()) - int(a.sum())
        test("paired_t", es.paired_t(diffs).p, ahead)
        test("sign_flip", es.sign_flip_p(diffs), ahead)
        only_b = only_a = 0
        rule_open = naive_open = True
        for used, (x, y) in enumerate(pairs, 1):
            only_b += y and not x
            only_a += x and not y
            decision = es.decide(only_b, only_a, used)
            if rule_open and (decision in ("B", "no_difference") or used == n):
                rule_open = False
                want["stopping_rule"]["for_b"] += decision == "B"
                want["stopping_rule"]["tasks"] += used
            p = es.mcnemar_exact_p(only_b, only_a)
            if naive_open and (p <= 0.05 or used == n):
                naive_open = False
                test("mcnemar_every_task", p, only_b - only_a)
                want["mcnemar_every_task"]["tasks"] += used
        test("mcnemar", es.mcnemar_exact_p(only_b, only_a), only_b - only_a)

    got = methods.score_block(cell, passed)
    assert set(got) == set(methods.METHODS)
    for name, row in got.items():
        if "covered_k" in row:
            assert row["covered_k"] == want[name]["yes"], name
        if name in methods.TESTS and cell.diff == 0:
            assert row["false_positive_k"] == want[name]["for_b"] + want[name]["for_a"], name
        elif name in methods.TESTS:
            assert row["power_k"] == want[name]["for_b"], name
            assert row.get("wrong_way_k", 0) == want[name]["for_a"], name
        if "tasks_sum" in row:
            assert row["tasks_sum"] == want[name]["tasks"], name


def test_exact_coverage_of_a_known_case_lies_within_the_monte_carlo_error():
    """t interval, 1 trial, 100 tasks, rate 0.60: the exact coverage is a binomial sum."""
    cell = grid.Cell(grid.LATENT, 100, 1, 60, 0, 50, 0)
    k = np.arange(101)
    means = (np.arange(100)[None, :] < k[:, None]).astype(float)
    lo, hi = es.t_interval_many(means)
    pmf = np.array([es.binom_cdf(i, 100, 0.6) - es.binom_cdf(i - 1, 100, 0.6) for i in k])
    exact = pmf[(lo <= 0.6) & (0.6 <= hi)].sum()
    row = next(r for r in runner.run_cell(cell, 2_000, STAMP) if r["method"] == "t_interval")
    assert abs(row["covered_k"] / 2_000 - exact) < 4 * row["covered_mc_error_points"] / 100


def test_first_block_of_a_full_cell_is_the_small_cell(monkeypatch):
    cell = grid.small_grid()[0]
    seen = []
    monkeypatch.setattr(runner, "score_block", lambda c, passed: seen.append(passed) or
                        methods.score_block(c, passed[:20]))
    runner.run_cell(cell, 2_000, STAMP)
    runner.run_cell(cell, 4_000, STAMP)
    assert np.array_equal(seen[0], seen[1])
    assert not np.array_equal(seen[1], seen[2])


# Shards

@pytest.fixture
def quick(monkeypatch):
    """The small grid with 50 runs, for the file handling."""
    monkeypatch.setitem(grid.RUNS, "small", 50)


def run(folder, shard, shards, commit=COMMIT):
    return runner.run_shard("small", shard, shards, folder, commit, log=lambda text: None)


def test_shards_and_restart_give_the_same_file(tmp_path, quick):
    whole = run(tmp_path / "one", 1, 1)
    runner.merge([whole], "small", tmp_path / "one.ndjson")
    parts = [run(tmp_path / "three", i, 3) for i in (1, 2, 3)]
    runner.merge(parts, "small", tmp_path / "three.ndjson")
    # Interrupted in the middle of a line of the second cell.
    whole.write_bytes(whole.read_bytes()[: int(len(whole.read_bytes()) * 0.2)])
    run(tmp_path / "one", 1, 1)
    runner.merge([whole], "small", tmp_path / "again.ndjson")
    data = (tmp_path / "one.ndjson").read_bytes()
    assert data == (tmp_path / "three.ndjson").read_bytes() == (tmp_path / "again.ndjson").read_bytes()
    assert b"\r" not in data
    rows = read_ndjson(tmp_path / "one.ndjson")
    assert len(rows) == 8 * len(methods.METHODS)
    assert {row["commit"] for row in rows} == {COMMIT} and {row["source"] for row in rows} == {"sim"}


def test_a_finished_shard_is_not_run_again(tmp_path, quick, monkeypatch):
    run(tmp_path, 1, 1)
    monkeypatch.setattr(runner, "run_cell", lambda *a: pytest.fail("a finished cell ran again"))
    run(tmp_path, 1, 1)


def test_other_commit_or_missing_shard_is_refused(tmp_path, quick):
    first = run(tmp_path, 1, 2)
    with pytest.raises(ValueError, match="another commit"):
        run(tmp_path, 1, 2, commit="b" * 40)
    with pytest.raises(ValueError, match="expected"):
        runner.merge([first], "small", tmp_path / "out.ndjson")
    second = run(tmp_path, 2, 2, commit="b" * 40)
    with pytest.raises(ValueError, match="version"):
        runner.merge([first, second], "small", tmp_path / "out.ndjson")
    with pytest.raises(ValueError, match="40"):
        run(tmp_path, 1, 2, commit="main")


# The rule, with planted results

def planted(changes=None):
    """Rows of the small grid in which every claim holds and every control fails, then `changes`."""
    rows = []
    for cell in grid.small_grid():
        for method in methods.METHODS:
            held = 1_700 if method in rule.CONTROLS else 1_900
            held = (changes or {}).get((method, cell.tasks, cell.rate, cell.diff), held)
            row = {"cell_id": cell.cell_id, "method": method, "runs": 2_000}
            if method in methods.INTERVALS:
                row["covered_k"] = held
            else:
                row["false_positive_k" if cell.diff == 0 else "power_k"] = 2_000 - held
            rows.append(row)
    return rows


def test_planted_good_results_pass():
    assert rule.check(planted(), "small") == ([], [])


def test_method_below_the_limit_fails_only_in_its_range():
    errors, _ = rule.check(planted({("t_interval", 30, 60, 0): 1_800}), "small")
    assert len(errors) == 1 and "claim not met: t_interval" in errors[0]
    assert rule.check(planted({("t_interval", 30, 95, 0): 1_500}), "small") == ([], [])


def test_too_many_false_positives_fail():
    errors, _ = rule.check(planted({("sign_flip", 100, 60, 0): 1_800}), "small")
    assert len(errors) == 1 and "sign_flip" in errors[0]


@pytest.mark.parametrize("method", rule.CONTROLS)
def test_a_control_that_passes_fails_the_check(method):
    errors, _ = rule.check(planted({(method, 100, 60, 0): 1_900}), "small")
    assert len(errors) == 1 and "negative control passes" in errors[0]


def test_monte_carlo_error_saves_neither_side():
    # 1,850 of 2,000 is under 0.93, but not clearly.
    errors, notes = rule.check(planted({("t_interval", 30, 60, 0): 1_850}), "small")
    assert errors == [] and len(notes) == 1
    errors, _ = rule.check(planted({("wilson_pooled", 30, 60, 0): 1_850}), "small")
    assert len(errors) == 1 and "negative control passes" in errors[0]


def test_limits_of_the_three_results():
    assert rule.status(1_860, 2_000) == rule.REACHED
    assert rule.status(1_859, 2_000) == rule.WITHIN_ERROR
    for n in (2_000, 10_000):
        low = max(k for k in range(int(0.9 * n), n) if rule.status(k, n) == rule.BELOW)
        assert es.cp_bound(low, n, 0.95, "upper") < 0.93 <= es.cp_bound(low + 1, n, 0.95, "upper")


def test_gaps_and_wrong_runs_fail():
    rows = planted()
    assert any("missing" in e for e in rule.check(rows[1:], "small")[0])
    assert any("repeated" in e for e in rule.check(rows + rows[:1], "small")[0])
    assert any("no cell" in e for e in rule.check([], "small")[0])
    rows[0] = rows[0] | {"runs": 100}
    assert any("100 runs" in e for e in rule.check(rows, "small")[0])


def test_a_stored_status_is_not_trusted():
    rows = planted({("clopper_pearson", 30, 60, 0): 1_700})
    for row in rows:
        row["status"] = "reached"
    assert len(rule.check(rows, "small")[0]) == 1


def test_the_committed_full_grid_passes_the_check():
    """The file is the measured result; the range of t_interval was narrowed after it (README)."""
    path = Path(__file__).resolve().parents[1] / "sim" / "results" / "full-grid.ndjson"
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    errors, _ = rule.check(rows, "full")
    assert errors == []
    failed = [r for r in rows if r["method"] == "t_interval" and r["cell_id"] in
              {c.cell_id for c in grid.cells_of("full") if c.rate == 85 and c.tasks == 30}
              and rule.status(rule.held_k(r), r["runs"]) == rule.BELOW]
    assert len(failed) == 19


def test_every_method_has_cells_in_range_in_both_grids():
    for name in ("small", "full"):
        for method in methods.METHODS:
            assert any(rule.in_range(method, cell) for cell in grid.cells_of(name)), (name, method)


# Table

def test_table_shows_counts_and_verdicts():
    rows = [row for cell in grid.small_grid() for row in runner.run_cell(cell, 50, STAMP)]
    text = table.markdown(rows)
    assert "%" not in text and "covered k of 50" in text and "Source: sim" in text
    assert all(f"| {method} |" in text for method in methods.METHODS)
    assert table.verdicts(planted())["t_interval"] == "holds: reached 0.93 in 4 of 4 cells"
    passing = table.verdicts(planted({("wilson_pooled", 100, 60, 0): 1_900}))["wilson_pooled"]
    assert passing.startswith("CONTROL PASSES")
