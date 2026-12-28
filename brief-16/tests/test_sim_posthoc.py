"""Post-hoc exact coverage of t_interval: the distribution, the finite sum and the link to the grid."""

from itertools import product

import numpy as np
import pytest

import evalstats as es
from labsim.evalruns import binary_icc
from sim import grid, posthoc_t_coverage as posthoc, runner


def test_cells_are_those_of_the_finding():
    cells = posthoc.cells()
    assert len(cells) == 36 and set(cells) <= set(grid.full_grid())
    assert {(c.tasks, c.rate, c.trials) for c in cells} == {(30, 85, 3), (30, 85, 5)}
    assert {c.rho_t + c.rho_i for c in cells} == {30, 50, 70, 90}


@pytest.mark.parametrize("trials, rho", [(3, 0.3), (5, 0.9), (5, 0.0)])
def test_pass_counts_have_the_moments_of_the_model(trials, rho):
    q = posthoc.pass_count_probabilities(trials, 0.85, rho)
    k = np.arange(trials + 1)
    assert q.sum() == pytest.approx(1, abs=1e-10)
    mean = q @ k / trials
    assert mean == pytest.approx(0.85, abs=1e-10)
    # Two trials of one task correlate as labsim says, which it computes in another way.
    both = q @ (k * (k - 1)) / (trials * (trials - 1))
    assert (both - mean**2) / (mean * (1 - mean)) == pytest.approx(binary_icc(0.85, rho), abs=1e-9)


def test_finite_sum_equals_every_ordered_outcome():
    tasks, trials, rate, rho = 5, 3, 0.6, 0.5
    q = posthoc.pass_count_probabilities(trials, rate, rho)
    want = 0.0
    for outcome in product(range(trials + 1), repeat=tasks):
        lo, hi = es.t_interval([k / trials for k in outcome])
        want += np.prod(q[list(outcome)]) * (lo <= rate <= hi)
    assert posthoc.exact_coverage(tasks, trials, rate, rho) == pytest.approx(want, abs=1e-12)


def test_simulated_counts_are_those_of_the_grid():
    cell = posthoc.cells()[0]
    stamp = {"grid": "full", "commit": "a" * 40, "code_sha256": "0" * 64}
    row = next(r for r in runner.run_cell(cell, 2_500, stamp) if r["method"] == "t_interval")
    assert posthoc.simulated_covered_k(cell, 2_500) == row["covered_k"]


def test_report_is_labelled_and_agrees_with_a_short_simulation():
    rows = posthoc.compare([c for c in posthoc.cells() if c.trials == 3 and c.diff == 0], 2_000)
    assert all(row["label"] == "post-hoc" and abs(row["z"]) < 4 for row in rows)
    text = posthoc.report(rows)
    assert text.startswith("POST-HOC") and "source: sim" in text and "%" not in text
