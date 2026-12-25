"""One rate: exact and t intervals, a beta-binomial interval, the count gate, the design effect."""

import operator
from functools import lru_cache

import numpy as np
from scipy import special

MU_CELLS = 400
RHO_CELLS = 25


def _check_conf(conf):
    if not 0 < conf < 1:
        raise ValueError(f"conf must lie between 0 and 1, got {conf}")


def _counts(k, n):
    k, n = np.asarray(k), np.asarray(n)
    if k.dtype.kind not in "iu" or n.dtype.kind not in "iu":
        raise TypeError("counts must be integers")
    if np.any(n < 1) or np.any(k < 0) or np.any(k > n):
        raise ValueError("counts need n >= 1 and 0 <= k <= n")
    return k, n


def as_floats(values, ndim):
    """Numbers only: trial rows (dicts) have to go through evalstats.rows first."""
    array = np.asarray(values)
    if array.dtype.kind not in "biuf":
        raise TypeError("expected one number per task; reduce trial rows with evalstats.rows")
    if array.ndim != ndim:
        raise ValueError(f"expected {ndim} dimension(s), got {array.ndim}")
    array = array.astype(float)
    if not np.all(np.isfinite(array)):
        raise ValueError("values must be finite")
    return array


def _cp_lower(k, n, tail):
    # np.maximum only keeps betaincinv in its domain for k = 0, where the bound is 0.
    return np.where(k == 0, 0.0, special.betaincinv(np.maximum(k, 1), n - k + 1.0, tail))


def cp_interval_many(k, n, conf=0.95):
    _check_conf(conf)
    k, n = _counts(k, n)
    tail = (1 - conf) / 2
    return _cp_lower(k, n, tail), 1 - _cp_lower(n - k, n, tail)


@lru_cache(maxsize=None)
def cp_interval(k, n, conf=0.95):
    """Two-sided Clopper-Pearson interval; k of n tasks, one outcome per task."""
    lo, hi = cp_interval_many(k, n, conf)
    return float(lo), float(hi)


@lru_cache(maxsize=None)
def cp_bound(k, n, conf=0.95, side="lower"):
    """One-sided Clopper-Pearson bound: the whole error 1 - conf lies on one side."""
    _check_conf(conf)
    k, n = _counts(k, n)
    if side == "lower":
        return float(_cp_lower(k, n, 1 - conf))
    if side == "upper":
        return float(1 - _cp_lower(n - k, n, 1 - conf))
    raise ValueError(f"side must be 'lower' or 'upper', got {side!r}")


def wilson_interval_many(k, n, conf=0.95):
    _check_conf(conf)
    k, n = _counts(k, n)
    z = special.ndtri(1 - (1 - conf) / 2)
    rate = k / n
    centre = (rate + z * z / (2 * n)) / (1 + z * z / n)
    half = z * np.sqrt(rate * (1 - rate) / n + z * z / (4.0 * n * n)) / (1 + z * z / n)
    return np.maximum(centre - half, 0.0), np.minimum(centre + half, 1.0)


def wilson_interval(k, n, conf=0.95):
    """Wilson score interval. Here only as the negative control over pooled trials."""
    lo, hi = wilson_interval_many(k, n, conf)
    return float(lo), float(hi)


def t_interval_many(means, conf=0.95):
    _check_conf(conf)
    means = as_floats(means, 2)
    n = means.shape[1]
    if n < 2:
        raise ValueError("a t interval needs at least 2 tasks")
    centre = means.mean(axis=1)
    half = special.stdtrit(n - 1, 1 - (1 - conf) / 2) * means.std(axis=1, ddof=1) / np.sqrt(n)
    return centre - half, centre + half


def t_interval(task_means, conf=0.95):
    """t interval on one mean per task.

    Not clipped to [0, 1]. It has width 0 when all task means are equal, and it is too narrow near
    the ceiling: use beta_binomial_interval for rates above 0.85.
    """
    lo, hi = t_interval_many(as_floats(task_means, 1)[None, :], conf)
    return float(lo[0]), float(hi[0])


@lru_cache(maxsize=32)
def _bb_table(trials):
    """Log likelihood of k = 0..trials passes in one task; shape (trials + 1, mu cells * rho cells).

    The binomial coefficient is left out: it does not depend on mu or rho.
    """
    mu = (np.arange(MU_CELLS) + 0.5) / MU_CELLS
    rho = (np.arange(RHO_CELLS) + 0.5) / RHO_CELLS
    size = (1 - rho) / rho
    a, b = mu[:, None] * size, (1 - mu)[:, None] * size
    k = np.arange(trials + 1)[:, None, None]
    table = special.betaln(a + k, b + trials - k) - special.betaln(a, b)
    return table.reshape(trials + 1, -1)


def _bb_quantiles(loglik, conf):
    loglik = loglik - loglik.max(axis=1, keepdims=True)
    cell = np.exp(loglik).reshape(len(loglik), MU_CELLS, RHO_CELLS).sum(axis=2)
    cdf = np.cumsum(cell, axis=1)
    cdf /= cdf[:, -1:]
    rows = np.arange(len(cdf))
    out = []
    for q in ((1 - conf) / 2, 1 - (1 - conf) / 2):
        i = (cdf < q).sum(axis=1)
        before = np.where(i > 0, cdf[rows, i - 1], 0.0)
        out.append((i + (q - before) / (cdf[rows, i] - before)) / MU_CELLS)
    return out


def beta_binomial_interval_many(passes, trials, conf=0.95):
    """Intervals for passes[run, task] with the same number of trials in every task."""
    _check_conf(conf)
    trials = operator.index(trials)
    passes, _ = _counts(passes, trials)
    if passes.ndim != 2 or passes.shape[1] < 1:
        raise ValueError("passes must have the shape (runs, tasks)")
    # The likelihood needs only the number of tasks with k passes; many runs share it.
    hist = np.stack([(passes == k).sum(axis=1) for k in range(trials + 1)], axis=1)
    hist, back = np.unique(hist, axis=0, return_inverse=True)
    table = _bb_table(trials)
    parts = [_bb_quantiles(hist[i : i + 256] @ table, conf) for i in range(0, len(hist), 256)]
    lo, hi = (np.concatenate(side) for side in zip(*parts))
    back = back.reshape(-1)
    return lo[back], hi[back]


def beta_binomial_interval(passes, trials, conf=0.95):
    """Equal-tailed posterior interval for the pass rate mu, from the passes of each task.

    Model: the pass probability of a task is Beta with mean mu and intraclass correlation rho; the
    trials of a task are independent given that probability. Prior: mu and rho independent and
    uniform on (0, 1). Grid: the midpoints of 400 cells for mu and 25 cells for rho; quantiles are
    interpolated inside a mu cell. `trials` is one number or one number per task. With one trial
    per task rho drops out and the result is the interval of Beta(k + 1, n - k + 1).
    """
    _check_conf(conf)
    passes = np.asarray(passes)
    if passes.ndim != 1 or passes.size == 0:
        raise ValueError("passes must hold one count per task")
    trials = np.asarray(trials)
    if trials.ndim == 1 and trials.shape != passes.shape:
        raise ValueError("trials must be one number or one number per task")
    passes, trials = _counts(passes, np.broadcast_to(trials, passes.shape))
    loglik = 0.0
    for m in np.unique(trials):
        loglik = loglik + np.bincount(passes[trials == m], minlength=m + 1) @ _bb_table(int(m))
    lo, hi = _bb_quantiles(loglik[None, :], conf)
    return float(lo[0]), float(hi[0])


def _anova(matrix):
    groups = [as_floats(row, 1) for row in matrix]
    if len(groups) < 2 or any(len(g) == 0 for g in groups):
        raise ValueError("need at least 2 tasks with at least 1 trial each")
    sizes = np.array([len(g) for g in groups])
    total = sizes.sum()
    if total == len(groups):
        return sizes, float("nan")
    means = np.array([g.mean() for g in groups])
    grand = np.concatenate(groups).mean()
    between = (sizes * (means - grand) ** 2).sum() / (len(groups) - 1)
    within = sum(((g - m) ** 2).sum() for g, m in zip(groups, means)) / (total - len(groups))
    size0 = (total - (sizes**2).sum() / total) / (len(groups) - 1)
    spread = between + (size0 - 1) * within
    return sizes, (between - within) / spread if spread > 0 else float("nan")


def icc(matrix):
    """One-way ANOVA estimate of the correlation between trials; matrix[task][trial].

    It can be negative. nan when it cannot be estimated: one trial per task, or all trials equal.
    """
    return float(_anova(matrix)[1])


def design_effect(matrix):
    """1 + (m - 1) * icc, never below 1; the trials count as trials / design_effect.

    With unequal numbers of trials m is sum(m_i^2) / sum(m_i). With one trial per task it is 1. It
    is nan when all trials of all tasks are equal: the data hold no information on the correlation.
    """
    sizes, rho = _anova(matrix)
    if sizes.max() == 1:
        return 1.0
    return float(np.maximum(1.0, 1 + ((sizes**2).sum() / sizes.sum() - 1) * rho))


@lru_cache(maxsize=None)
def min_passes(n, target, conf=0.95):
    """Smallest k of n whose one-sided lower bound reaches the target."""
    for k in range(n + 1):
        if cp_bound(k, n, conf) >= target:
            return k
    raise ValueError(f"no count of {n} tasks reaches a lower bound of {target}")
