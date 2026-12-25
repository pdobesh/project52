"""evalstats against scipy, the golden file and the numbers of the brief."""

import json
import math
import re
from pathlib import Path

import numpy as np
import pytest
from scipy import integrate, stats

import evalstats as es
from evalstats import make_golden

BRIEF = Path(__file__).resolve().parents[1]
GOLDEN = json.loads((BRIEF / "contracts" / "stats-golden-v1.json").read_text(encoding="utf-8"))


# --- golden file ---------------------------------------------------------------------------------


@pytest.mark.parametrize("case", GOLDEN["cases"], ids=lambda c: c["id"])
def test_golden_case(case):
    result = getattr(es, case["fn"])(**case["args"])
    assert result == pytest.approx(
        tuple(case["expect"]) if isinstance(case["expect"], list) else case["expect"],
        abs=case["tol"],
        rel=0,
    )


def test_golden_file_shape():
    cases = GOLDEN["cases"]
    assert set(GOLDEN) == {"schema", "cases"} and GOLDEN["schema"] == "stats-golden/v1"
    assert len(cases) >= 40
    assert len({c["id"] for c in cases}) == len(cases)
    assert all(set(c) == {"id", "fn", "args", "expect", "tol"} for c in cases)
    assert {c["fn"] for c in cases} == {"cp_interval", "cp_bound", "mcnemar_exact_p", "binom_cdf"}
    example = {
        "args": {"conf": 0.95, "k": 0, "n": 30},
        "expect": [0.0, 0.1157],
        "fn": "cp_interval",
        "id": "cp-0-30",
        "tol": 0.0001,
    }
    assert example in cases


def test_golden_file_is_the_output_of_the_script():
    path = BRIEF / "contracts" / "stats-golden-v1.json"
    assert path.read_bytes() == make_golden.render(make_golden.build()).encode()


def test_golden_script_does_not_use_the_tested_code():
    source = (BRIEF / "evalstats" / "make_golden.py").read_text(encoding="utf-8")
    imported = re.findall(r"^(?:from|import) (\S+)", source, flags=re.MULTILINE)
    assert set(imported) <= {"json", "sys", "fractions", "math", "pathlib"}


# --- one rate ------------------------------------------------------------------------------------


@pytest.mark.parametrize("n", [1, 15, 30, 200])
def test_intervals_against_scipy(n):
    for k in sorted({*range(0, n + 1, 1 + n // 25), n}):
        reference = stats.binomtest(k, n)
        for ours, method in ((es.cp_interval, "exact"), (es.wilson_interval, "wilson")):
            assert ours(k, n) == pytest.approx(tuple(reference.proportion_ci(0.95, method)), abs=1e-9)
        lower = stats.binomtest(k, n, alternative="greater").proportion_ci(0.95).low
        upper = stats.binomtest(k, n, alternative="less").proportion_ci(0.95).high
        assert es.cp_bound(k, n) == pytest.approx(lower, abs=1e-9)
        assert es.cp_bound(k, n, side="upper") == pytest.approx(upper, abs=1e-9)


def test_numbers_of_the_brief_for_one_rate():
    assert [round(x, 4) for x in es.cp_interval(0, 30)] == [0.0, 0.1157]
    assert [round(x, 2) for x in es.cp_interval(7, 15)] == [0.21, 0.73]
    assert [round(x, 2) for x in es.cp_interval(90, 100)] == [0.82, 0.95]


@pytest.mark.parametrize("n, k", [(30, 28), (60, 54), (100, 87), (200, 170)])
def test_gate(n, k):
    assert es.min_passes(n, 0.80) == k
    assert es.cp_bound(k, n) >= 0.80 > es.cp_bound(k - 1, n)


def test_gate_that_no_count_can_reach():
    with pytest.raises(ValueError):
        es.min_passes(10, 0.80)
    assert es.min_passes(14, 0.80) == 14


def test_t_interval_against_scipy():
    means = np.random.default_rng(1).integers(0, 4, size=(5, 40)) / 3
    lo, hi = es.t_interval_many(means)
    for i, row in enumerate(means):
        expected = stats.t.interval(0.95, len(row) - 1, row.mean(), stats.sem(row))
        assert es.t_interval(row) == pytest.approx(tuple(expected), abs=1e-12)
        assert (lo[i], hi[i]) == pytest.approx(es.t_interval(row), abs=1e-12)


@pytest.mark.parametrize("k, n", [(0, 30), (30, 30), (27, 30), (95, 100), (190, 200)])
def test_beta_binomial_with_one_trial_is_the_beta_posterior(k, n):
    expected = stats.beta.interval(0.95, k + 1, n - k + 1)
    assert es.beta_binomial_interval([1] * k + [0] * (n - k), 1) == pytest.approx(expected, abs=2e-4)


def test_beta_binomial_against_a_direct_integration():
    passes, trials = [3] * 25 + [2] * 3 + [0] * 2, 3

    def density(mu):
        def joint(rho):
            size = (1 - rho) / rho
            return math.exp(
                stats.betabinom.logpmf(passes, trials, mu * size, (1 - mu) * size).sum() + 25
            )

        return integrate.fixed_quad(np.vectorize(joint), 0, 1, n=30)[0]

    lo, hi = es.beta_binomial_interval(passes, trials)
    grid = np.linspace(0.5, 1, 401)[1:-1]
    mass = np.array([density(mu) for mu in grid])
    cdf = np.cumsum(mass) / mass.sum()
    assert (lo, hi) == pytest.approx((np.interp(0.025, cdf, grid), np.interp(0.975, cdf, grid)), abs=2e-3)


def test_beta_binomial_forms_agree():
    passes = np.random.default_rng(2).binomial(3, 0.9, size=(300, 30))
    lo, hi = es.beta_binomial_interval_many(passes, 3)
    for i in range(0, 300, 60):
        assert (lo[i], hi[i]) == pytest.approx(es.beta_binomial_interval(passes[i], 3), abs=1e-12)
        assert (lo[i], hi[i]) == pytest.approx(es.beta_binomial_interval(passes[i], [3] * 30), abs=1e-12)


def test_beta_binomial_takes_unequal_trials():
    mixed = es.beta_binomial_interval([3, 1, 2, 5], [3, 1, 3, 5])
    assert 0 < mixed[0] < mixed[1] < 1
    with pytest.raises(ValueError):
        es.beta_binomial_interval([3, 1], [3, 1, 3])


def test_design_effect():
    same = [[True] * 3] * 15 + [[False] * 3] * 15
    assert es.icc(same) == pytest.approx(1) and es.design_effect(same) == pytest.approx(3)
    assert es.design_effect([[True], [False]]) == 1.0
    assert math.isnan(es.design_effect([[True] * 3] * 15))
    assert es.icc([[True, False]] * 10) < 0 and es.design_effect([[True, False]] * 10) == 1.0


def test_design_effect_against_the_anova_f_and_the_pitfall_of_the_brief():
    rng = np.random.default_rng(3)
    # A trial copies the value of its task with probability sqrt(0.5): correlation 0.5.
    task = rng.random((4000, 1)) < 0.6
    copied = rng.random((4000, 3)) < math.sqrt(0.5)
    matrix = np.where(copied, task, rng.random((4000, 3)) < 0.6)
    f = stats.f_oneway(*matrix[:200].astype(float)).statistic
    assert es.icc(matrix[:200]) == pytest.approx((f - 1) / (f + 2))
    # "At a correlation of 0.5, 90 trials count as 45."
    assert 90 / es.design_effect(matrix) == pytest.approx(45, abs=1.5)


# --- pairs ---------------------------------------------------------------------------------------


def test_mcnemar_against_scipy():
    b, c = np.meshgrid(np.arange(25), np.arange(25))
    many = es.mcnemar_exact_p_many(b, c)
    for i, j in np.ndindex(b.shape):
        n = int(b[i, j] + c[i, j])
        expected = stats.binomtest(int(b[i, j]), n, 0.5).pvalue if n else 1.0
        assert many[i, j] == pytest.approx(expected, abs=1e-12)
        assert es.mcnemar_exact_p(int(b[i, j]), int(c[i, j])) == many[i, j]
    assert round(es.mcnemar_exact_p(0, 8), 4) == 0.0078


def test_paired_t_against_scipy():
    diffs = np.random.default_rng(4).integers(-3, 4, size=(6, 30)) / 3
    t, p = es.paired_t_many(diffs)
    for i, row in enumerate(diffs):
        expected = stats.ttest_1samp(row, 0)
        assert es.paired_t(row) == pytest.approx((expected.statistic, expected.pvalue), abs=1e-12)
        assert (t[i], p[i]) == pytest.approx(es.paired_t(row), abs=1e-12)
    assert es.paired_t([0.0] * 5) == (0.0, 1.0)


@pytest.mark.parametrize("scale", [1 / 3, 0.1234567])
def test_sign_flip_against_scipy(scale):
    # scale 1/3 uses the convolution, the other one the enumeration
    diffs = np.random.default_rng(5).integers(-2, 4, size=12) * scale
    expected = stats.permutation_test(
        (diffs,), np.sum, permutation_type="samples", n_resamples=np.inf
    ).pvalue
    assert es.sign_flip_p(diffs) == pytest.approx(expected, abs=1e-12)


def test_sign_flip_with_one_trial_is_mcnemar():
    for b, c in [(0, 0), (7, 0), (12, 5), (60, 40)]:
        diffs = [1] * b + [-1] * c + [0] * 10
        assert es.sign_flip_p(diffs) == pytest.approx(es.mcnemar_exact_p(b, c), abs=1e-12)


@pytest.mark.parametrize("tasks, trials", [(30, 1), (100, 3), (200, 5)])
def test_sign_flip_forms_agree(tasks, trials):
    rng = np.random.default_rng(6)
    diffs = rng.binomial(trials, 0.7, (40, tasks)) - rng.binomial(trials, 0.6, (40, tasks))
    diffs[0] = 0
    many = es.sign_flip_p_many(diffs, trials)
    assert many == pytest.approx([es.sign_flip_p(row / trials) for row in diffs], abs=1e-10)


def test_sign_flip_refuses_to_approximate():
    values = np.random.default_rng(7).normal(size=21)
    with pytest.raises(ValueError):
        es.sign_flip_p(values)
    assert 0 < es.sign_flip_p(values[:20]) <= 1


def test_noninferiority_bound_against_scipy():
    diffs = np.random.default_rng(8).integers(-3, 4, size=50) / 3
    expected = stats.ttest_1samp(diffs, 0, alternative="greater").confidence_interval(0.95).low
    assert es.noninferiority_bound(diffs) == pytest.approx(expected, abs=1e-12)
    assert es.noninferiority_bound_many(diffs[None, :])[0] == es.noninferiority_bound(diffs)


# --- detectable difference -----------------------------------------------------------------------

TABLE = {
    30: (None, 27.5, 32.5),
    60: (16.5, 20.5, 23.5),
    100: (13.0, 16.0, 18.5),
    200: (9.5, 11.5, 13.0),
    300: (7.5, 9.5, 10.5),
}


@pytest.mark.parametrize("n", TABLE)
@pytest.mark.parametrize("column, disagreement", [(0, 0.2), (1, 0.3), (2, 0.4)])
def test_table_of_the_brief(n, column, disagreement):
    assert es.detectable_difference(n, disagreement) == TABLE[n][column]


def test_power_against_a_plain_enumeration():
    n, only_b, only_a = 30, 0.25, 0.10
    power = 0.0
    for b in range(n + 1):
        for c in range(n + 1 - b):
            if b > c and stats.binomtest(b, b + c, 0.5).pvalue <= 0.05:
                power += stats.multinomial.pmf([b, c, n - b - c], n, [only_b, only_a, 0.65])
    assert es.mcnemar_power(n, 0.35, 15) == pytest.approx(power, abs=1e-12)


def test_power_numbers_of_the_brief():
    # The brief prints 0.19; exact enumeration gives 0.185, also with rejections in both directions.
    assert es.mcnemar_power(30, 0.35, 15) == pytest.approx(0.1849, abs=5e-5)
    assert round(es.mcnemar_power(30, 0.35, 15, sides=1), 2) == 0.28
    assert es.mcnemar_power(130, 0.35, 15) >= 0.80 > es.mcnemar_power(125, 0.35, 15)
    assert es.mcnemar_power(105, 0.35, 15, sides=1) >= 0.80 > es.mcnemar_power(100, 0.35, 15, sides=1)


# --- stopping rule -------------------------------------------------------------------------------


def test_e_value_numbers_of_the_brief():
    assert round(es.e_value(6, 0), 1) == 18.1
    assert round(es.e_value(7, 0), 1) == 31.9


@pytest.mark.parametrize("b, c", [(0, 0), (3, 9), (12, 4), (40, 30)])
def test_e_value_against_the_integral(b, c):
    integral = integrate.quad(lambda t: t**b * (1 - t) ** c, 0.5, 1, epsabs=0, epsrel=1e-12)[0]
    assert es.e_value(b, c) == pytest.approx(2 ** (b + c + 1) * integral, rel=1e-9)


def test_e_value_is_stable_up_to_200():
    for b in range(0, 201, 5):
        c = 200 - b
        log_e = 201 * math.log(2) + stats.beta.logsf(0.5, b + 1, c + 1)
        log_e += math.lgamma(b + 1) + math.lgamma(c + 1) - math.lgamma(202)
        assert math.log(es.e_value(b, c)) == pytest.approx(log_e, abs=1e-8)


def test_a_stop_for_b_needs_7_one_way_disagreements():
    stops = [(b, c) for b in range(201) for c in range(201 - b) if es.decide(b, c, 200) == "B"]
    assert min(b - c for b, c in stops) == 7
    assert min(b for b, _ in stops) == 7
    assert es.decide(7, 0, 10) == "B" and es.decide(6, 0, 10) == "continue"


def test_decide_follows_the_two_formulas():
    for b in range(0, 101, 3):
        for c in range(0, 101, 3):
            ratio = (0.714 / 0.5) ** b * (0.286 / 0.5) ** c
            assert es.futility(b, c) == pytest.approx(ratio, rel=1e-9)
            assert not (es.e_value(b, c) >= 20 and ratio <= 0.105)
            expected = "B" if es.e_value(b, c) >= 20 else "no_difference" if ratio <= 0.105 else None
            assert es.decide(b, c, 200) == (expected or "no_decision")


def test_decide_looks_only_after_every_10_tasks():
    assert es.decide(9, 0, 19) == "continue" and es.decide(9, 0, 20) == "B"
    assert es.decide(0, 5, 9) == "continue" and es.decide(0, 5, 10) == "no_difference"
    assert es.decide(20, 15, 190) == "continue" and es.decide(20, 15, 200) == "no_decision"
    with pytest.raises(ValueError):
        es.decide(0, 0, 210)
    with pytest.raises(ValueError):
        es.decide(6, 5, 10)


def test_decide_many_agrees_with_decide():
    b, c = np.array([7, 0, 20, 3]), np.array([0, 5, 15, 3])
    for n_tasks in (45, 50, 200):
        names = [es.DECISIONS[i] for i in es.decide_many(b, c, n_tasks)]
        assert names == [es.decide(int(x), int(y), n_tasks) for x, y in zip(b, c)]


# --- arguments -----------------------------------------------------------------------------------


@pytest.mark.parametrize("k, n", [(-1, 10), (11, 10), (0, 0)])
def test_impossible_counts(k, n):
    with pytest.raises(ValueError):
        es.cp_interval(k, n)


def test_rates_are_not_counts():
    with pytest.raises(TypeError):
        es.cp_interval(0.5, 10)
