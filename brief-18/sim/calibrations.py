"""Simulate calibrations and apply the certificate and naive tuning to each of them.

There is no loop over runs. The certificate is a table lookup: for every m the largest number of
errors that still passes. A test compares it with `b18_certify.procedure.certify`.
"""

import hashlib
import math
from functools import lru_cache

import numpy as np
from scipy.optimize import brentq
from scipy.stats import binom, norm

from sim import scenarios as sc


def seed_for(root_seed: int, *path: str) -> int:
    """The seed rule of ds-interfaces-v1.md, section 4."""
    key = "/".join([str(root_seed), *path]).encode()
    return int.from_bytes(hashlib.sha256(key).digest()[:8], "big")


def block_rng(scenario_id: str, mode: str, block: int) -> np.random.Generator:
    path = ("sim", "b18-calibrations", f"{scenario_id}-{mode}", str(block))
    return np.random.Generator(np.random.PCG64(seed_for(sc.ROOT_SEED, *path)))


def separation(auroc: float) -> float:
    return math.sqrt(2) * float(norm.ppf(auroc))


def true_rates(accuracy, d, cutoff):
    """Share of tasks at or above the cut-off, and the error rate among them."""
    wrong = (1 - accuracy) * norm.sf(cutoff)
    share = accuracy * norm.sf(np.asarray(cutoff) - d) + wrong
    return share, wrong / share


def population_cutoff(accuracy: float, d: float, target: float) -> float:
    return brentq(lambda t: float(true_rates(accuracy, d, t)[0]) - target, -12, 12, xtol=1e-13)


def population_cutoffs(accuracy: float, d: float) -> np.ndarray:
    return np.array([population_cutoff(accuracy, d, q) for q in sc.TARGETS])


@lru_cache(maxsize=None)
def max_errors(n: int, x: float, delta: float = sc.DELTA) -> np.ndarray:
    """For m = 0..n the largest k with P(Bin(m, x) <= k) <= delta, or -1 when there is none."""
    m = np.arange(n + 1)
    k = np.zeros(n + 1, dtype=int)
    k[1:] = binom.ppf(delta, m[1:], x).astype(int) + 1
    for _ in range(3):
        k = np.where((k >= 0) & (binom.cdf(k, m, x) > delta), k - 1, k)
    k.setflags(write=False)
    return k


@lru_cache(maxsize=None)
def min_contradicting(n: int, x: float, conf: float = 0.95) -> np.ndarray:
    """For m = 0..n the smallest k whose exact one-sided lower bound is above x."""
    m = np.arange(n + 1)
    k = np.zeros(n + 1, dtype=int)
    k[1:] = np.maximum(binom.ppf(conf, m[1:], x).astype(int) - 1, 0)
    for _ in range(4):
        k = np.where(binom.sf(k - 1, m, x) >= 1 - conf, k + 1, k)
    k.setflags(write=False)
    return k


def draw_scores(rng, runs: int, n: int, accuracy: float, d: float):
    wrong = rng.random((runs, n)) >= accuracy
    scores = rng.standard_normal((runs, n)) + np.where(wrong, 0.0, d)
    return scores, wrong


def golden_cutoffs(scores: np.ndarray) -> np.ndarray:
    """Per run the scores at ranks 40, 70, 100, 130, 160 and 190 of 200, from the highest."""
    ranks = [round(q * scores.shape[1]) for q in sc.TARGETS]
    return -np.sort(-scores, axis=1)[:, [r - 1 for r in ranks]]


def counts(scores, wrong, cutoffs):
    """Automated tasks m and errors k per run and cut-off."""
    passed = [scores >= cutoffs[:, [j]] for j in range(cutoffs.shape[1])]
    m = np.stack([c.sum(axis=1) for c in passed], axis=1)
    k = np.stack([(c & wrong).sum(axis=1) for c in passed], axis=1)
    return m, k


def certified_index(m, k, n: int, x: float, delta: float = sc.DELTA) -> np.ndarray:
    """Index of the last cut-off accepted before the first failure, or -1."""
    passed = k <= max_errors(n, x, delta)[m]
    return np.logical_and.accumulate(passed, axis=1).sum(axis=1) - 1


def naive_index(m, k, x: float) -> np.ndarray:
    """Naive tuning: the loosest cut-off whose observed error is at most x, or -1."""
    ok = (m > 0) & (k <= x * m + 1e-9)
    last = ok.shape[1] - 1 - np.argmax(ok[:, ::-1], axis=1)
    return np.where(ok.any(axis=1), last, -1)


def simulate_block(rng, scenario, mode: str, runs: int):
    """One block: scores, errors and the cut-offs of every run."""
    d = separation(scenario.auroc)
    if mode == "golden":
        cutoffs = golden_cutoffs(draw_scores(rng, runs, sc.N_GOLDEN, scenario.accuracy, d)[0])
    else:
        cutoffs = np.tile(population_cutoffs(scenario.accuracy, d), (runs, 1))
    scores, wrong = draw_scores(rng, runs, scenario.n_tasks, scenario.accuracy, d)
    return scores, wrong, cutoffs


def _picked(values, index):
    return np.take_along_axis(values, np.maximum(index, 0)[:, None], axis=1)[:, 0]


def simulate(scenario, mode: str, runs: int = sc.RUNS, delta: float = sc.DELTA) -> dict:
    if runs % sc.BLOCK:
        raise ValueError(f"runs must be a multiple of {sc.BLOCK}")
    d = separation(scenario.auroc)
    total = dict.fromkeys(
        ("n_nothing", "n_violation", "n_naive_violation", "n_naive_nothing", "n_contradicted"), 0)
    share_sum = 0.0
    for block in range(runs // sc.BLOCK):
        rng = block_rng(scenario.scenario_id, mode, block)
        scores, wrong, cutoffs = simulate_block(rng, scenario, mode, sc.BLOCK)
        m, k = counts(scores, wrong, cutoffs)
        share, error = true_rates(scenario.accuracy, d, cutoffs)

        chosen = certified_index(m, k, scenario.n_tasks, scenario.x, delta)
        has = chosen >= 0
        chosen_share = np.where(has, _picked(share, chosen), 0.0)
        chosen_error = np.where(has, _picked(error, chosen), 0.0)
        naive = naive_index(m, k, scenario.x)

        hold_m = rng.binomial(sc.N_HOLDOUT, chosen_share)
        hold_k = rng.binomial(hold_m, chosen_error)
        contradicted = hold_k >= min_contradicting(sc.N_HOLDOUT, scenario.x)[hold_m]

        share_sum += float(chosen_share.sum())
        total["n_nothing"] += int((~has).sum())
        total["n_violation"] += int((has & (chosen_error > scenario.x)).sum())
        total["n_naive_nothing"] += int((naive < 0).sum())
        total["n_naive_violation"] += int(
            ((naive >= 0) & (_picked(error, naive) > scenario.x)).sum())
        total["n_contradicted"] += int((has & contradicted).sum())
    return {"runs": runs, "share_mean": round(share_sum / runs, 6), **total}


def grid_best_share(accuracy: float, auroc: float, x: float) -> float:
    """The largest share among the six cut-offs whose true error is at most x (0 if none)."""
    d = separation(auroc)
    _, error = true_rates(accuracy, d, population_cutoffs(accuracy, d))
    return max([q for q, e in zip(sc.TARGETS, error) if e <= x], default=0.0)


def any_threshold_best_share(accuracy: float, auroc: float, x: float) -> float:
    """The largest share that any threshold on this score could reach at a true error of x."""
    if 1 - accuracy <= x:
        return 1.0
    d = separation(auroc)
    t = brentq(lambda v: float(true_rates(accuracy, d, v)[1]) - x, -12, 8)
    return float(true_rates(accuracy, d, t)[0])
