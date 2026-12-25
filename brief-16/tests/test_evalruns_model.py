"""Models of the family evalruns: analytic values, simulation against them, refusals.

Simulation tests use fixed seeds and allow 4 Monte Carlo standard errors. The standard error comes from
the independent runs, never from pooled trials, which are correlated.
"""

import math

import numpy as np
import pytest

from labsim import evalruns as er

MODELS = {
    "latent": lambda rng, runs, tasks, trials, p: er.simulate(rng, runs, tasks, trials, p, 0.5, 0.2),
    "logistic": lambda rng, runs, tasks, trials, p: er.simulate_logistic_normal(
        rng, runs, tasks, trials, p, sigma_t=1.8, sigma_i=0.7
    ),
    "mixture": lambda rng, runs, tasks, trials, p: er.simulate_mixture(rng, runs, tasks, trials, p),
}


def rng(seed=1):
    return np.random.Generator(np.random.PCG64(seed))


def assert_mean(per_run, expected):
    error = per_run.std(ddof=1) / math.sqrt(per_run.size)
    assert error > 0
    assert abs(per_run.mean() - expected) <= 4 * error


@pytest.mark.parametrize(("rho", "expected"), [(0.5, 0.33), (0.7, 0.49), (0.9, 0.71)])
def test_binary_icc_of_the_brief(rho, expected):
    assert round(er.binary_icc(0.6, rho), 2) == expected


def test_disagreement_of_the_brief():
    assert round(er.disagreement(0.6, 0.6, 0.5), 2) == 0.32


@pytest.mark.parametrize("rho", [0.0, 0.3, 0.8, 1.0])
def test_analytic_values_match_the_arcsine_law_at_one_half(rho):
    # P(both positive) = 1/4 + asin(rho) / (2 pi), known in closed form only at p = 0.5
    law = 2 * math.asin(rho) / math.pi
    assert er.binary_icc(0.5, rho) == pytest.approx(law, abs=1e-10)
    assert er.disagreement(0.5, 0.5, rho) == pytest.approx((1 - law) / 2, abs=1e-10)


def test_analytic_limits():
    assert er.binary_icc(0.6, 0) == pytest.approx(0)
    assert er.binary_icc(0.6, 1) == pytest.approx(1)
    assert er.disagreement(0.6, 0.75, 0) == pytest.approx(0.6 * 0.25 + 0.4 * 0.75)
    assert er.disagreement(0.6, 0.75, 1) == pytest.approx(0.15, abs=1e-8)
    assert er.disagreement(0.6, 0.75, 0.5) == pytest.approx(er.disagreement(0.75, 0.6, 0.5))


@pytest.mark.parametrize(("rho_t", "rho_i"), [(0.5, 0.0), (0.5, 0.2), (0.7, 0.2)])
def test_simulation_agrees_with_the_analytic_values(rho_t, rho_i):
    p = (0.6, 0.75)
    out = er.simulate(rng(2), 4000, 50, 2, p, rho_t, rho_i)
    assert out.shape == (4000, 2, 50, 2)
    assert out.dtype == bool
    for c, rate in enumerate(p):
        first, second = out[:, c, :, 0], out[:, c, :, 1]
        differ = 2 * rate * (1 - rate) * (1 - er.binary_icc(rate, rho_t + rho_i))
        assert_mean((first != second).mean(axis=1), differ)
    assert_mean((out[:, 0, :, 0] != out[:, 1, :, 0]).mean(axis=1), er.disagreement(*p, rho_t))


@pytest.mark.parametrize("model", MODELS)
@pytest.mark.parametrize("p", [(0.3, 0.6), (0.6, 0.75), (0.9, 0.9)])
def test_marginal_rate_is_p(model, p):
    out = MODELS[model](rng(3), 4000, 50, 3, p)
    assert out.shape == (4000, 2, 50, 3)
    for c, rate in enumerate(p):
        assert_mean(out[:, c].mean(axis=(1, 2)), rate)


@pytest.mark.parametrize("p", [0.02, 0.6, 0.95])
@pytest.mark.parametrize("sigma", [0.0, 0.5, 1.8, 6.0])
def test_logistic_intercept_solves_the_marginal_rate(p, sigma):
    a = er.logistic_intercept(p, sigma)
    # an independent quadrature, split where the integrand is steep
    from scipy.integrate import quad

    def f(x):
        return math.exp(-x * x / 2) / math.sqrt(2 * math.pi) / (1 + math.exp(-(a + sigma * x)))

    middle = -a / sigma if sigma else 0.0
    points = sorted({-9.0, min(max(middle, -8.9), 8.9), 9.0})
    total = sum(quad(f, lo, hi, epsabs=1e-12)[0] for lo, hi in zip(points, points[1:]))
    assert total == pytest.approx(p, abs=1e-8)


def test_mixture_has_the_stated_share_of_constant_tasks():
    # with rho = 0 and 40 trials an ordinary task at 0.5 is constant with probability 2 ** -39
    out = er.simulate_mixture(rng(4), 2000, 50, 40, (0.575, 0.575), rho_t=0.0)
    assert er.mixture_rates((0.575,), 0.2, 0.05)[0] == pytest.approx(0.5)
    assert_mean(out.all(axis=(1, 3)).mean(axis=1), 0.2)
    assert_mean((~out.any(axis=(1, 3))).mean(axis=1), 0.05)


def test_same_seed_gives_the_same_outcomes_across_blocks(monkeypatch):
    monkeypatch.setattr(er, "BLOCK_DRAWS", 1000)
    args = (25, 30, 3, (0.6, 0.75), 0.5, 0.2)
    first = er.simulate(rng(5), *args)
    assert np.array_equal(first, er.simulate(rng(5), *args))
    assert not np.array_equal(first, er.simulate(rng(6), *args))
    assert not np.array_equal(first[0], first[-1])


def test_full_residual_correlation_makes_trials_equal():
    out = er.simulate(rng(7), 20, 30, 3, (0.6,), 0.8, 0.2)
    assert (out == out[..., :1]).all()


@pytest.mark.parametrize(
    "change",
    [
        {"p": (0.0, 0.5)},
        {"p": (0.5, 1.0)},
        {"p": (float("nan"),)},
        {"p": ()},
        {"p": 0.6},
        {"rho_t": -0.1},
        {"rho_i": -0.1},
        {"rho_t": 0.9, "rho_i": 0.2},
        {"rho_t": float("nan")},
        {"runs": 0},
        {"tasks": 0},
        {"trials": 0},
        {"trials": 1.5},
    ],
)
def test_invalid_parameters_are_refused(change):
    good = {"runs": 2, "tasks": 3, "trials": 1, "p": (0.6, 0.6), "rho_t": 0.5, "rho_i": 0.2}
    assert er.simulate(rng(), **good).shape == (2, 2, 3, 1)
    with pytest.raises(ValueError):
        er.simulate(rng(), **{**good, **change})


def test_invalid_parameters_of_the_other_models_are_refused():
    assert er.simulate_logistic_normal(rng(), 2, 3, 1, (0.6,)).shape == (2, 1, 3, 1)
    assert er.simulate_mixture(rng(), 2, 3, 1, (0.6,)).shape == (2, 1, 3, 1)
    for bad in ({"sigma_t": -1}, {"sigma_i": -1}, {"sigma_t": float("nan")}, {"sigma_t": float("inf")}):
        with pytest.raises(ValueError):
            er.simulate_logistic_normal(rng(), 2, 3, 1, (0.6,), **bad)
    for bad in (
        {"always_pass": -0.1},
        {"always_fail": -0.1},
        {"always_pass": 0.6, "always_fail": 0.4},
        {"always_pass": 0.7},  # above the pass rate
        {"always_fail": 0.4},  # leaves at most 0.6
        {"rho_t": 1.2},
    ):
        with pytest.raises(ValueError):
            er.simulate_mixture(rng(), 2, 3, 1, (0.6,), **bad)


@pytest.mark.parametrize("call", [lambda r: er.binary_icc(0.6, r), lambda r: er.disagreement(0.6, 0.6, r)])
def test_analytic_functions_refuse_an_impossible_correlation(call):
    assert 0 <= call(0.5) <= 1
    for bad in (-0.1, 1.1, float("nan")):
        with pytest.raises(ValueError):
            call(bad)
