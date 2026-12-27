"""Detectors against scipy, hand tables and a naive second implementation."""

import math

import numpy as np
import pytest
from scipy.stats import chi2_contingency, chisquare, ks_2samp

from b19_monitor import detectors


def _rng(seed):
    return np.random.Generator(np.random.PCG64(seed))


def test_ks_equals_scipy_asymp():
    rng = _rng(1)
    reference = np.sort(np.round(rng.standard_normal(2000), 2))
    for case in range(200):
        n = (50, 137, 200)[case % 3]
        batch = np.round(rng.standard_normal(n) + 0.3 * (case % 4), 2)
        if case % 2:
            batch[: n // 3] = 0.0
        distance, p_value = detectors.ks_test(reference, batch)
        other = ks_2samp(batch, reference, method="asymp")
        assert distance == pytest.approx(other.statistic, abs=1e-12)
        assert p_value == pytest.approx(other.pvalue, rel=1e-9)


def test_ks_left_continuous_variant_is_wrong_on_zeros():
    reference = np.linspace(-2.0, 2.0, 1001)
    batch = np.concatenate([np.full(120, 0.0), np.linspace(-2.0, -0.01, 80)])
    points = np.sort(batch)
    # Must fail: the batch function continuous from the left.
    wrong = np.max(
        np.abs(
            np.searchsorted(points, points, "left") / len(points)
            - np.searchsorted(reference, points, "right") / len(reference)
        )
    )
    right = ks_2samp(batch, reference, method="asymp").statistic
    assert detectors.ks_statistic(reference, batch) == pytest.approx(right, abs=1e-12)
    assert abs(wrong - right) > 0.1


def test_ks_critical_distance_of_the_plan():
    assert detectors.ks_p_value(0.1494, 200, 20000) > 0.00025 > detectors.ks_p_value(0.1496, 200, 20000)
    assert detectors.ks_p_value(0.1551, 200, 20000) > 0.000125 > detectors.ks_p_value(0.1553, 200, 20000)


def test_chi2_mix_equals_scipy():
    reference = {"a": 6000, "b": 4000, "c": 10000}
    batch = {"a": 75, "b": 35, "c": 90}
    statistic, p_value = detectors.chi2_mix(batch, reference)
    table = [[75, 35, 90], [6000, 4000, 10000]]
    other = chi2_contingency(table, correction=False)
    assert statistic == pytest.approx(other.statistic, rel=1e-9)
    assert p_value == pytest.approx(other.pvalue, rel=1e-9)


def test_merging_depends_on_reference_and_batch_size_only():
    reference = {"a": 9000, "b": 9000, "rare": 100, "small": 1900}
    cells = detectors.merge_cells({"a": 100, "b": 100}, reference)
    # "rare" expects 1 of 200, so __other__ takes the smallest remaining category too.
    assert [c[0] for c in cells] == ["a", "b", "__other__"]
    assert cells[-1] == ("__other__", 0, 2000)
    many = detectors.merge_cells({"a": 1, "b": 1, "rare": 198}, reference)
    assert [c[0] for c in many] == [c[0] for c in cells]
    assert many[-1][1] == 198


def test_unknown_category_goes_to_other():
    reference = {"a": 100, "b": 100}
    cells = detectors.merge_cells({"a": 90, "b": 90, "zzz": 20}, reference)
    # The reference has no __other__, so it takes the alphabetically first of the equal ones.
    assert cells == [("b", 90, 100), ("__other__", 110, 100)]
    assert detectors.chi2_mix({"a": 200}, {"a": 100}) == (0.0, 1.0)


def test_zero_share_equals_chisquare_with_two_cells():
    statistic, p_value = detectors.chi2_share(30, 2000, 0.02)
    other = chisquare([30, 1970], [40, 1960])
    assert statistic == pytest.approx(other.statistic, rel=1e-9)
    assert p_value == pytest.approx(other.pvalue, rel=1e-9)


def test_zero_share_floor():
    # With no zeros in the reference the floor 5/M keeps one random zero from alarming.
    assert detectors.chi2_share(1, 2000, 0.0)[1] > 0.05
    assert detectors.chi2_share(0, 2000, 0.0)[1] == pytest.approx(0.025, abs=0.002)
    assert detectors.chi2_share(13, 2000, 0.0)[1] > 0.000125 > detectors.chi2_share(14, 2000, 0.0)[1]


def test_cusum_hand_table():
    z = [1.0, 2.0, 0.0, -1.0, -2.0, -1.5, 0.5, 3.0, 0.0, -0.25]
    expected = [
        (0.5, 0.0), (2.0, 0.0), (1.5, 0.0), (0.0, 0.5), (0.0, 2.0),
        (0.0, 3.0), (0.0, 2.0), (2.5, 0.0), (2.0, 0.0), (1.25, 0.0),
    ]
    pair = (0.0, 0.0)
    for value, want in zip(z, expected, strict=True):
        pair = detectors.cusum_step(*pair, value, 0.5)
        assert pair == pytest.approx(want)


def test_cusum_equals_naive_implementation():
    rng = _rng(2)
    for _ in range(1000):
        series = rng.standard_normal(30) + rng.normal()
        pair = (0.0, 0.0)
        # Plain floats: the same sums over every suffix, without numpy scalar arithmetic.
        up, down = (series - 0.5).tolist(), (-series - 0.5).tolist()
        for i, value in enumerate(series):
            pair = detectors.cusum_step(*pair, float(value), 0.5)
            upper = max([0.0] + [sum(up[j : i + 1]) for j in range(i + 1)])
            lower = max([0.0] + [sum(down[j : i + 1]) for j in range(i + 1)])
            assert pair == pytest.approx((upper, lower), abs=1e-9)


def test_bernoulli_weights_and_no_reset_inside_a_batch():
    a, b = detectors.bernoulli_weights(0.2, 0.3)
    assert (a, b) == pytest.approx((0.405465, -0.133531), abs=1e-6)
    assert detectors.bernoulli_cusum_step(0.0, 50, 200, 0.2, 0.3) == pytest.approx(50 * a + 150 * b)
    assert detectors.bernoulli_cusum_step(1.0, 0, 200, 0.2, 0.3) == 0.0
    with pytest.raises(ValueError):
        detectors.bernoulli_weights(0.0, 0.1)


def test_surprise_is_cut_off():
    assert detectors.surprise(0.0) == pytest.approx(300 * math.log(10))
