import math

import numpy as np
import pytest
from scipy.stats import norm

from b19_monitor import detectors
from b19_score import tables


def markov_arl(h, k=0.5, states=100):
    """Brook-Evans run length of the one-sided CUSUM, iid N(0, 1), no simulation."""
    width = 2 * h / (2 * states - 1)
    mid = np.arange(states) * width
    step = mid[None, :] - mid[:, None] + k
    q = norm.cdf(step + width / 2) - norm.cdf(step - width / 2)
    q[:, 0] = norm.cdf(step[:, 0] + width / 2)
    return float(np.linalg.solve(np.eye(states) - q, np.ones(states))[0])


@pytest.mark.parametrize("h, expected", [(5, 930.3), (4, 335.3)])
def test_exact_run_length(h, expected):
    assert markov_arl(h) == pytest.approx(expected, rel=0.003)


@pytest.fixture(scope="module")
def built():
    return tables.build()


@pytest.mark.parametrize("index, expected, tol", [(0, 930, 27), (1, 106.4, 3.5)])
def test_table_a(built, index, expected, tol):
    assert built["a"][index]["mean_run_length"] == pytest.approx(expected, abs=tol)


@pytest.mark.parametrize("index, expected, tol", [(0, 1016, 125), (1, 4461, 236), (2, 1346, 142)])
def test_table_b(built, index, expected, tol):
    assert built["b"][index]["alarmed"] == pytest.approx(expected, abs=tol)


def test_order_of_rows(built):
    known, small, large = (r["alarmed"] for r in built["b"])
    assert small > large > known


def test_seed_repeats_and_blocks_differ():
    assert np.array_equal(tables.run_lengths("ar1", 0), tables.run_lengths("ar1", 0))
    assert not np.array_equal(tables.run_lengths("ar1", 0), tables.run_lengths("ar1", 1))


def test_innovation_variance_one_would_not_pass():
    """AR(1) with innovation variance 1 has a much shorter run length than the row."""
    rng = np.random.default_rng(1)
    s, z, first = np.zeros(1000), np.zeros(1000), np.zeros(1000, dtype=int)
    for step in range(1, 5000):
        z = 0.5 * z + rng.standard_normal(1000) if step > 1 else rng.standard_normal(1000) / math.sqrt(0.75)
        s = tables.cusum_step(s, z)
        first[(first == 0) & (s > tables.H)] = step
        if first.all():
            break
    assert abs(first.mean() - 106.4) > 3.5


def test_recursion_matches_the_monitor():
    rng = np.random.default_rng(2)
    up, down = np.zeros(1), np.zeros(1)
    s_plus = s_minus = 0.0
    for z in rng.standard_normal(500) + 0.2:
        up, down = tables.cusum_step(up, z), tables.cusum_step(down, -z)
        s_plus, s_minus = detectors.cusum_step(s_plus, s_minus, float(z), tables.K)
        assert (up[0], down[0]) == pytest.approx((s_plus, s_minus), abs=1e-9)


def test_print_shows_counts(built):
    text = tables.format_tables(built)
    assert f"{built['b'][1]['alarmed']} of 20000" in text and "proves" not in text
    assert tables.to_bytes(built).endswith(b"}\n")
