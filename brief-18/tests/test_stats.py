"""Exact helpers against the shared golden cases, scipy and hand-checked edge cases."""

import json
from pathlib import Path

import pytest
from scipy import stats as scipy_stats

from b18_certify import stats

GOLDEN = Path(__file__).resolve().parents[2] / "brief-16" / "contracts" / "stats-golden-v1.json"


def test_every_shared_golden_case():
    if not GOLDEN.exists():
        pytest.skip("stats-golden-v1.json is not in this checkout")
    document = json.loads(GOLDEN.read_text(encoding="utf-8"))
    assert document["schema"] == "stats-golden/v1" and document["cases"]
    for case in document["cases"]:
        result = getattr(stats, case["fn"])(**case["args"])
        if isinstance(case["expect"], list):
            result = list(result)
        assert result == pytest.approx(case["expect"], abs=case["tol"], rel=0), case["id"]


def test_case_of_the_interfaces():
    assert stats.cp_interval(0, 30) == pytest.approx((0.0, 0.1157), abs=1e-4)


@pytest.mark.parametrize(
    "k, m, x, p, upper",
    [
        (0, 28, 0.10, 0.052335, 0.101466),
        (0, 29, 0.10, 0.047101, 0.098145),
        (0, 58, 0.05, 0.051047, 0.050339),
        (0, 59, 0.05, 0.048495, 0.049508),
        (1, 45, 0.10, 0.052368, 0.101134),
        (1, 46, 0.10, 0.048004, 0.099024),
        (12, 200, 0.10, 0.032047, 0.095401),
        (13, 200, 0.10, 0.056562, 0.101357),
        (38, 500, 0.10, 0.039340, 0.098428),
        (39, 500, 0.10, 0.055015, 0.100650),
        (65, 800, 0.10, 0.040725, 0.098940),
        (66, 800, 0.10, 0.052871, 0.100297),
    ],
)
def test_facts_of_the_brief(k, m, x, p, upper):
    assert stats.binom_cdf(k, m, x) == pytest.approx(p, abs=1e-6)
    assert stats.cp_bound(k, m) == pytest.approx(upper, abs=1e-6)
    assert (stats.binom_cdf(k, m, x) <= 0.05) == (stats.cp_bound(k, m) <= x)


def test_agrees_with_scipy():
    for n in (1, 7, 40, 200, 1000):
        for k in sorted({0, 1, n // 10, n // 2, n - 1, n}):
            for p in (0.001, 0.1, 0.5, 0.97):
                assert stats.binom_cdf(k, n, p) == pytest.approx(
                    scipy_stats.binom.cdf(k, n, p), abs=1e-10
                )
            exact = scipy_stats.binomtest(k, n).proportion_ci(0.95, "exact")
            assert stats.cp_interval(k, n) == pytest.approx((exact.low, exact.high), abs=1e-9)


def test_test_and_bound_agree_at_the_limit_over_the_sizes():
    k = -1
    for m in range(1, 1001, 9):
        while stats.binom_cdf(k + 1, m, 0.10) <= 0.05:
            k += 1
        for count in {max(k, 0), k + 1}:
            passes = stats.binom_cdf(count, m, 0.10) <= 0.05
            assert passes == (stats.cp_bound(count, m) <= 0.10), (count, m)


def test_edges():
    assert stats.binom_cdf(-1, 5, 0.1) == 0.0
    assert stats.binom_cdf(5, 5, 0.1) == 1.0
    assert stats.binom_cdf(0, 0, 0.1) == 1.0
    assert (stats.binom_cdf(2, 5, 0.0), stats.binom_cdf(2, 5, 1.0)) == (1.0, 0.0)
    assert (stats.cp_bound(0, 0), stats.cp_bound(0, 0, side="lower")) == (1.0, 0.0)
    assert (stats.cp_bound(7, 7), stats.cp_bound(0, 7, side="lower")) == (1.0, 0.0)
    assert stats.cp_bound(65, 800, side="lower") == pytest.approx(0.065904, abs=1e-6)
    assert [stats.mcnemar_exact_p(*pair) for pair in ((0, 0), (5, 5), (6, 0), (6, 1))] == (
        pytest.approx([1.0, 1.0, 0.03125, 0.125], abs=1e-12)
    )


@pytest.mark.parametrize(
    "call",
    [
        lambda: stats.cp_bound(3, 2),
        lambda: stats.cp_bound(-1, 2),
        lambda: stats.cp_bound(1, 2, conf=1.0),
        lambda: stats.cp_bound(1, 2, side="both"),
        lambda: stats.binom_cdf(1, -2, 0.5),
        lambda: stats.binom_cdf(1, 2, 1.5),
        lambda: stats.mcnemar_exact_p(-1, 2),
    ],
)
def test_bad_values_are_refused(call):
    with pytest.raises(ValueError):
        call()


def test_counts_must_be_integers():
    with pytest.raises(TypeError):
        stats.cp_bound(1.0, 10)
