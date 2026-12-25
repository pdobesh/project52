"""Family `evalruns`: simulated pass or fail outcomes of configurations on shared tasks.

Every simulator returns a bool array of shape (runs, configs, tasks, trials), and the marginal pass rate
of configuration c is p[c]. Three models of how outcomes vary between tasks:

- simulate: latent normal, the formula of the brief. The pass probability is exactly p[c].
- simulate_logistic_normal: a mixed logistic model with a normal task effect, the model type of
  NIST AI 800-3. The intercept is solved numerically so that the marginal rate is p[c].
- simulate_mixture: some tasks always pass, some always fail, the rest follow the latent normal model
  at the rate that makes the marginal rate exactly p[c].

Tasks are drawn anew in every run, so p is a rate over the task population, not over the drawn tasks.
"""

import math

import numpy as np
from scipy.integrate import quad
from scipy.optimize import brentq
from scipy.special import expit, logit, ndtri

# Normals of one block of runs, in float32: about 16 MB. The block size decides the order of the draws, so
# a change of it changes the simulated outcomes and the hashes of evalruns-v1.
BLOCK_DRAWS = 4_000_000

# Trapezoid rule for the expectation over a standard normal; for a smooth integrand that vanishes at both
# ends its error is far below the tolerance of the solver.
_NODES = np.linspace(-9.0, 9.0, 3601)
_WEIGHTS = np.exp(-0.5 * _NODES**2)
_WEIGHTS /= _WEIGHTS.sum()


def _check_shape(runs, tasks, trials):
    for name, value in (("runs", runs), ("tasks", tasks), ("trials", trials)):
        if isinstance(value, bool) or not isinstance(value, (int, np.integer)) or value < 1:
            raise ValueError(f"{name} must be a positive integer, got {value!r}")


def _check_rates(p):
    rates = np.asarray(p, dtype=float)
    if rates.ndim != 1 or rates.size == 0:
        raise ValueError("p must be a non-empty sequence of pass rates, one per configuration")
    if not np.all((rates > 0) & (rates < 1)):  # also refuses NaN
        raise ValueError(f"every pass rate must lie strictly between 0 and 1, got {list(p)}")
    return rates


def _check_rhos(rho_t, rho_i):
    # The small allowance is for sums such as 0.7 + 0.2 + 0.1 in binary floating point.
    if not (rho_t >= 0 and rho_i >= 0 and rho_t + rho_i <= 1 + 1e-12):
        raise ValueError(f"need rho_t >= 0, rho_i >= 0 and rho_t + rho_i <= 1, got {rho_t}, {rho_i}")


def _check_correlation(rho):
    if not 0 <= rho <= 1:
        raise ValueError(f"the correlation must lie in [0, 1], got {rho}")


def _blocks(runs, draws_per_run):
    step = max(1, BLOCK_DRAWS // draws_per_run)
    for start in range(0, runs, step):
        yield start, min(runs, start + step)


def _normals(rng, shape, sd):
    values = rng.standard_normal(shape, dtype=np.float32)
    values *= np.float32(sd)
    return values


def _task_effects(rng, runs, configs, tasks, sd_task, sd_config):
    """Shared task effect plus task-by-configuration effect, shape (runs, configs, tasks, 1)."""
    shared = _normals(rng, (runs, 1, tasks, 1), sd_task)
    if sd_config == 0:
        return shared
    return shared + _normals(rng, (runs, configs, tasks, 1), sd_config)


def simulate(rng, runs, tasks, trials, p, rho_t, rho_i):
    """Latent normal model: z(p_c) + sqrt(rho_t) u_i + sqrt(rho_i) w_ci + sqrt(1-rho_t-rho_i) e_cit > 0."""
    _check_shape(runs, tasks, trials)
    rates = _check_rates(p)
    _check_rhos(rho_t, rho_i)
    configs = rates.size
    threshold = ndtri(rates).astype(np.float32).reshape(1, configs, 1, 1)
    noise_sd = math.sqrt(max(0.0, 1 - rho_t - rho_i))
    passed = np.empty((runs, configs, tasks, trials), dtype=bool)
    for start, stop in _blocks(runs, configs * tasks * trials):
        n = stop - start
        effects = _task_effects(rng, n, configs, tasks, math.sqrt(rho_t), math.sqrt(rho_i))
        latent = _normals(rng, (n, configs, tasks, trials), noise_sd)
        latent += effects + threshold
        np.greater(latent, 0, out=passed[start:stop])
    return passed


def logistic_intercept(p, sigma):
    """Intercept a with E[expit(a + sigma Z)] = p for a standard normal Z."""
    rate = float(_check_rates([p])[0])
    if not (sigma >= 0 and math.isfinite(sigma)):
        raise ValueError(f"the standard deviation must be finite and not negative, got {sigma}")
    if sigma == 0:
        return float(logit(rate))
    limit = abs(logit(rate)) + 9 * sigma + 1
    return brentq(lambda a: float(_WEIGHTS @ expit(a + sigma * _NODES)) - rate, -limit, limit, xtol=1e-12)


def simulate_logistic_normal(rng, runs, tasks, trials, p, sigma_t=1.8, sigma_i=0.0):
    """Mixed logistic model: P(pass) = expit(a_c + sigma_t u_i + sigma_i w_ci), trials independent given it.

    The standard deviations are on the logit scale. The default 1.8 is about pi / sqrt(3), the standard
    deviation of the logistic distribution, so half of the latent variance is between tasks.
    """
    _check_shape(runs, tasks, trials)
    rates = _check_rates(p)
    if not (sigma_t >= 0 and sigma_i >= 0):
        raise ValueError(f"need sigma_t >= 0 and sigma_i >= 0, got {sigma_t}, {sigma_i}")
    configs = rates.size
    sigma = math.hypot(sigma_t, sigma_i)
    intercepts = np.array([logistic_intercept(rate, sigma) for rate in rates], dtype=np.float32)
    passed = np.empty((runs, configs, tasks, trials), dtype=bool)
    for start, stop in _blocks(runs, configs * tasks * trials):
        n = stop - start
        effects = _task_effects(rng, n, configs, tasks, sigma_t, sigma_i)
        chance = expit(effects + intercepts.reshape(1, configs, 1, 1))
        np.less(rng.random((n, configs, tasks, trials), dtype=np.float32), chance, out=passed[start:stop])
    return passed


def mixture_rates(p, always_pass, always_fail):
    """Pass rate of the ordinary tasks of simulate_mixture that gives the marginal rates p."""
    rates = _check_rates(p)
    if not (always_pass >= 0 and always_fail >= 0 and always_pass + always_fail < 1):
        raise ValueError("need always_pass >= 0, always_fail >= 0 and a sum below 1")
    # Compared on the marginal rates: at the limits the quotient below can round to just under 1.
    if not np.all((rates > always_pass) & (rates < 1 - always_fail)):
        raise ValueError(
            f"every pass rate must lie strictly between always_pass and 1 - always_fail, got {list(p)}"
        )
    return (rates - always_pass) / (1 - always_pass - always_fail)


def simulate_mixture(
    rng, runs, tasks, trials, p, always_pass=0.2, always_fail=0.05, rho_t=0.5, rho_i=0.0
):
    """Mix: a task always passes or always fails with the given probabilities, for every configuration."""
    _check_shape(runs, tasks, trials)
    ordinary = mixture_rates(p, always_pass, always_fail)
    passed = simulate(rng, runs, tasks, trials, ordinary, rho_t, rho_i)
    kind = rng.random((runs, 1, tasks, 1))
    passed |= kind < always_pass
    passed &= kind < 1 - always_fail
    return passed


def _both_pass(p_a, p_b, rho):
    """P(X > -z(p_a), Y > -z(p_b)) of a bivariate normal: Plackett's integral over the correlation."""
    a, b = ndtri(p_a), ndtri(p_b)

    def density(angle):
        return math.exp(-(a * a + b * b - 2 * a * b * math.sin(angle)) / (2 * math.cos(angle) ** 2))

    if p_a == p_b:  # the same integrand without 0/0 at correlation 1

        def density(angle):  # noqa: F811
            return math.exp(-a * a / (1 + math.sin(angle)))

    area = quad(density, 0, math.asin(rho), epsabs=1e-12, epsrel=1e-12)[0]
    return p_a * p_b + area / (2 * math.pi)


def binary_icc(p, rho):
    """Correlation of two pass or fail outcomes at rate p whose latent normals correlate by rho.

    With rho = rho_t + rho_i these are two trials of one configuration on one task.
    """
    rate = float(_check_rates([p])[0])
    _check_correlation(rho)
    return (_both_pass(rate, rate, rho) - rate * rate) / (rate * (1 - rate))


def disagreement(p_a, p_b, rho_t):
    """Share of tasks on which one trial of A and one trial of B differ, in the latent normal model."""
    rate_a, rate_b = (float(rate) for rate in _check_rates([p_a, p_b]))
    _check_correlation(rho_t)
    return rate_a + rate_b - 2 * _both_pass(rate_a, rate_b, rho_t)
