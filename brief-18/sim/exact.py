"""Exact values for fixed cut-offs, without random numbers. They check the simulation."""

import numpy as np
from scipy.optimize import brentq
from scipy.stats import binom

from sim import scenarios as sc
from sim.calibrations import max_errors, population_cutoff, separation, true_rates


def pass_probability(accuracy, auroc, n, x, cutoff_index, delta=sc.DELTA) -> float:
    """P(the test of this one cut-off passes), summed over the number of automated tasks."""
    d = separation(auroc)
    t = population_cutoff(accuracy, d, sc.TARGETS[cutoff_index])
    share, error = true_rates(accuracy, d, t)
    m = np.arange(n + 1)
    return float(np.sum(binom.pmf(m, n, share) * binom.cdf(max_errors(n, x, delta), m, error)))


def nothing_certified(scenario) -> float:
    """P(the first cut-off fails)."""
    s = scenario
    return 1 - pass_probability(s.accuracy, s.auroc, s.n_tasks, s.x, 0)


def boundary_accuracy(cutoff_index: int, auroc: float, x: float) -> float:
    """Accuracy at which the true error of this cut-off is just above x."""
    d = separation(auroc)

    def gap(accuracy):
        t = population_cutoff(accuracy, d, sc.TARGETS[cutoff_index])
        return float(true_rates(accuracy, d, t)[1]) - x

    return brentq(gap, 0.3, 0.99, xtol=1e-12) - 1e-7


def boundary_scenario() -> sc.Scenario:
    accuracy = boundary_accuracy(sc.BOUNDARY_CUTOFF, sc.BOUNDARY_AUROC, sc.BOUNDARY_X)
    return sc.Scenario(sc.BOUNDARY_ID, accuracy, sc.BOUNDARY_AUROC, sc.BOUNDARY_N, sc.BOUNDARY_X,
                       ("fixed",))
