"""b20_grade/exact.py against the values of the plan and, when it is there, stats-golden-v1 of Brief 16."""

import json
from pathlib import Path

import pytest

from b20_grade import exact

GOLDEN = Path(__file__).resolve().parents[3] / "brief-16" / "contracts" / "stats-golden-v1.json"


def close(got, expected, tol):
    got = got if isinstance(got, (tuple, list)) else [got]
    expected = expected if isinstance(expected, list) else [expected]
    assert got == pytest.approx(expected, abs=tol, rel=0)


@pytest.mark.parametrize("k, n, interval", [
    (0, 30, [0.0, 0.1157]), (285, 300, [0.9189, 0.9717]), (13, 13, [0.7530, 1.0]), (0, 14, [0.0, 0.2316]),
])
def test_intervals_of_the_plan(k, n, interval):
    close(exact.cp_interval(k, n, 0.95), interval, 1e-4)


def test_bounds_of_the_plan():
    close(exact.cp_interval(0, 100)[1], 0.0362, 1e-4)
    close(exact.cp_bound(13, 13, 0.95, "lower"), 0.7942, 1e-4)
    close(exact.cp_bound(0, 14, 0.95, "upper"), 0.1926, 1e-4)


@pytest.mark.parametrize("b, c, p", [(15, 2, 0.00235), (6, 0, 0.03125), (5, 0, 0.0625), (0, 0, 1.0)])
def test_mcnemar_of_the_plan(b, c, p):
    close(exact.mcnemar_exact_p(b, c), p, 1e-5)


def test_ends_are_exact():
    assert exact.cp_interval(0, 7)[0] == 0.0
    assert exact.cp_interval(7, 7)[1] == 1.0
    assert exact.binom_cdf(7, 7, 0.3) == 1.0


def test_large_n_does_not_overflow():
    low, high = exact.cp_interval(1500, 3000)
    assert 0.48 < low < 0.5 < high < 0.52


@pytest.mark.parametrize("call", [
    lambda: exact.cp_interval(3, 2), lambda: exact.cp_interval(0, 0), lambda: exact.cp_interval(-1, 5),
    lambda: exact.cp_interval(1, 5, 1.0), lambda: exact.cp_bound(1, 5, 0.95, "both"),
    lambda: exact.binom_cdf(1, 5, 1.5), lambda: exact.mcnemar_exact_p(-1, 0),
])
def test_out_of_range(call):
    with pytest.raises(ValueError):
        call()


@pytest.mark.skipif(not GOLDEN.is_file(), reason="stats-golden-v1.json of Brief 16 is not there")
def test_every_case_of_stats_golden_v1():
    cases = json.loads(GOLDEN.read_text(encoding="utf-8"))["cases"]
    assert cases
    for case in cases:
        close(getattr(exact, case["fn"])(**case["args"]), case["expect"], case["tol"])
