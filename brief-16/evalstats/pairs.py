"""Two configurations on the same tasks: tests, a bound and the detectable difference."""

from functools import lru_cache
from typing import NamedTuple

import numpy as np
from scipy import special, stats

from .rates import _check_conf, as_floats

MAX_DENOMINATOR = 2520
MAX_ENUMERATED = 20


class PairedT(NamedTuple):
    t: float
    p: float


def binom_cdf(k, n, p):
    """P(X <= k) for X ~ Binomial(n, p)."""
    if n < 0 or not 0 <= p <= 1:
        raise ValueError("need n >= 0 and 0 <= p <= 1")
    return float(stats.binom.cdf(k, n, p))


def mcnemar_exact_p_many(b, c):
    b, c = np.asarray(b), np.asarray(c)
    if b.dtype.kind not in "iu" or c.dtype.kind not in "iu":
        raise TypeError("counts must be integers")
    if np.any(b < 0) or np.any(c < 0):
        raise ValueError("counts must not be negative")
    return np.minimum(1.0, 2 * special.bdtr(np.minimum(b, c), b + c, 0.5))


@lru_cache(maxsize=None)
def mcnemar_exact_p(b, c):
    """Two-sided exact McNemar test: twice the smaller binomial tail, at most 1.

    b and c count tasks, with one trial per task and configuration. Over trial pairs the
    false-positive rate is too high.
    """
    return float(mcnemar_exact_p_many(b, c))


def paired_t_many(diffs):
    diffs = as_floats(diffs, 2)
    n = diffs.shape[1]
    if n < 2:
        raise ValueError("a paired t test needs at least 2 tasks")
    mean, sd = diffs.mean(axis=1), diffs.std(axis=1, ddof=1)
    # Equal differences can leave a rounding error in the standard deviation.
    sd = np.where(np.ptp(diffs, axis=1) == 0, 0.0, sd)
    with np.errstate(divide="ignore", invalid="ignore"):
        t = np.where((mean == 0) & (sd == 0), 0.0, mean / (sd / np.sqrt(n)))
    return t, 2 * special.stdtr(n - 1, -np.abs(t))


def paired_t(diffs):
    """Two-sided paired t test on one difference per task; returns (t, p).

    All differences 0 gives p = 1. All differences equal and not 0 gives p = 0, whatever the number
    of tasks: use sign_flip_p there.
    """
    t, p = paired_t_many(as_floats(diffs, 1)[None, :])
    return PairedT(float(t[0]), float(p[0]))


def _as_lattice(diffs):
    """Integers a with diffs = a / D for the smallest D that fits, or None."""
    for d in range(1, MAX_DENOMINATOR + 1):
        scaled = diffs * d
        whole = np.rint(scaled)
        if np.all(np.abs(scaled - whole) <= 1e-9 * d):
            return whole.astype(int)
    return None


def _flip_tail(sizes, observed):
    """P(|sum of +-sizes| >= observed) with fair signs, by convolution over the sizes."""
    pmf = np.ones(1)  # of the sum of the sizes that get a plus sign
    for size in sizes:
        grown = np.zeros(len(pmf) + size)
        grown[: len(pmf)] += pmf / 2
        grown[size:] += pmf / 2
        pmf = grown
    total = len(pmf) - 1
    signed = 2 * np.arange(total + 1) - total
    return min(1.0, float(pmf[np.abs(signed) >= observed].sum()))


def sign_flip_p(diffs):
    """Two-sided exact sign-flip test on one difference per task; the statistic is |sum(diffs)|.

    Assumption: the tasks are independent and, under the null hypothesis, the difference of every
    task is symmetric around 0. That holds when the two configurations are exchangeable within a
    task; "equal mean" alone is weaker. The p value covers all 2^n sign patterns and uses no random
    numbers: differences of pass rates lie on a lattice (multiples of 1/D, D up to 2520), where the
    distribution of the sum is a convolution. Other values are enumerated for at most 20 tasks
    with a difference; with more tasks the function raises an error and does not approximate.
    """
    diffs = as_floats(diffs, 1)
    if diffs.size == 0:
        raise ValueError("need at least 1 task")
    diffs = diffs[diffs != 0]
    if diffs.size == 0:
        return 1.0
    whole = _as_lattice(diffs)
    if whole is not None:
        return _flip_tail(sorted(np.abs(whole).tolist()), abs(int(whole.sum())))
    if diffs.size > MAX_ENUMERATED:
        raise ValueError("differences are not multiples of 1/D; no exact test above 20 tasks")
    sums = np.zeros(1)
    for size in np.abs(diffs):
        sums = np.concatenate([sums - size, sums + size])
    slack = 1e-12 * np.abs(diffs).sum()
    return float(np.mean(np.abs(sums) >= abs(diffs.sum()) - slack))


@lru_cache(maxsize=4)
def _flip_kernel(top, trials):
    """Frequencies for sums in -top..top: log|cos| and sign per size, and window sums per bound."""
    # The odd length 2 * top + 1 keeps every cosine away from 0.
    angle = 2 * np.pi * np.arange(top + 1) / (2 * top + 1)
    cosine = np.cos(np.outer(np.arange(1, trials + 1), angle))
    weight = np.where(np.arange(top + 1) == 0, 1.0, 2.0) / (2 * top + 1)
    waves = 2 * np.cos(np.outer(np.arange(top + 1), angle))
    waves[0] = 1.0
    window = np.cumsum(waves, axis=0) * weight  # row s: P(|sum| <= s) = window[s] @ phi
    return np.log(np.abs(cosine)), cosine < 0, window


def sign_flip_p_many(pass_diffs, trials):
    """sign_flip_p for pass_diffs[run, task] = passes of B minus passes of A, `trials` trials each.

    Same exact null distribution as sign_flip_p, through its characteristic function. The absolute
    error is below 1e-10, so a p value smaller than that is not resolved.
    """
    diffs = np.asarray(pass_diffs)
    if diffs.dtype.kind not in "iu" or diffs.ndim != 2:
        raise TypeError("pass_diffs must be integers with the shape (runs, tasks)")
    diffs = diffs.astype(np.int64)
    if trials < 1 or np.any(np.abs(diffs) > trials):
        raise ValueError("a difference cannot exceed the number of trials")
    top = diffs.shape[1] * trials
    log_cos, negative, window = _flip_kernel(top, trials)
    sizes = np.abs(diffs)
    counts = np.stack([(sizes == s).sum(axis=1) for s in range(1, trials + 1)], axis=1)
    observed = np.abs(diffs.sum(axis=1))
    out = np.ones(len(diffs))
    for i in range(0, len(diffs), 1024):
        part = slice(i, i + 1024)
        sign = 1 - 2 * ((counts[part] @ negative.astype(np.int64)) % 2)
        phi = sign * np.exp(counts[part] @ log_cos)
        inside = np.einsum("ij,ij->i", window[np.maximum(observed[part] - 1, 0)], phi)
        out[part] = np.where(observed[part] == 0, 1.0, 1 - inside)
    return np.clip(out, 0.0, 1.0)


def noninferiority_bound_many(diffs, conf=0.95):
    _check_conf(conf)
    diffs = as_floats(diffs, 2)
    n = diffs.shape[1]
    if n < 2:
        raise ValueError("the bound needs at least 2 tasks")
    return diffs.mean(axis=1) - special.stdtrit(n - 1, conf) * diffs.std(axis=1, ddof=1) / np.sqrt(n)


def noninferiority_bound(diffs, conf=0.95):
    """One-sided lower t bound for the mean difference (new minus reference) over tasks.

    The new configuration is non-inferior when the bound lies above -margin; the margin is fixed
    before the run. Assumptions: independent tasks, and enough of them for the mean to be close to
    normal. With all differences equal the bound is the mean itself and says nothing about
    uncertainty.
    """
    return float(noninferiority_bound_many(as_floats(diffs, 1)[None, :], conf)[0])


@lru_cache(maxsize=None)
def _rejects_for_b(n, alpha, sides):
    """table[m, b]: do b of m disagreements for B lead to a rejection in favour of B?"""
    m, b = np.meshgrid(np.arange(n + 1), np.arange(n + 1), indexing="ij")
    tail = special.bdtr(np.clip(m - b, 0, None), m, 0.5)  # P(X >= b) for Binomial(m, 0.5)
    return (b <= m) & (2 * b > m) & (sides * tail <= alpha)


def mcnemar_power(n, disagreement, points, alpha=0.05, sides=2):
    """Exact probability that McNemar's test finds B better, by enumeration of (b, c).

    Tasks are independent. A task is "only B correct" with probability (disagreement + d) / 2 and
    "only A correct" with (disagreement - d) / 2, where d = points / 100. A rejection in the wrong
    direction does not count.
    """
    d = points / 100
    if n < 1 or not 0 < disagreement <= 1 or abs(d) > disagreement + 1e-12 or sides not in (1, 2):
        raise ValueError("need n >= 1, 0 < disagreement <= 1, |points| / 100 <= disagreement")
    share = min(1.0, max(0.0, (disagreement + d) / (2 * disagreement)))
    m = np.arange(n + 1)
    given_m = stats.binom.pmf(m[None, :], m[:, None], share)
    power_m = (given_m * _rejects_for_b(n, alpha, sides)).sum(axis=1)
    return float(stats.binom.pmf(m, n, disagreement) @ power_m)


@lru_cache(maxsize=None)
def detectable_difference(n, disagreement, alpha=0.05, power=0.80):
    """Smallest difference in points, on a grid of 0.5, that mcnemar_power finds with `power`.

    Two-sided exact McNemar test at `alpha`, one trial per task. `disagreement` is the expected
    share of tasks on which the configurations disagree, held fixed while the difference grows; it
    is also the largest possible difference. None when even that difference has too little power.
    """
    for half_points in range(1, int(disagreement * 200 + 1e-9) + 1):
        if mcnemar_power(n, disagreement, half_points / 2, alpha) >= power:
            return half_points / 2
    return None
