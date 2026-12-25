"""Exact binomial statistics for Brief 17 (standard library only)."""
from math import exp, lgamma, log, log1p


def _pmf_sum(lo, hi, n, p):
    """P(lo <= X <= hi) for X ~ Binomial(n, p), terms computed in log space."""
    if lo > hi:
        return 0.0
    if p <= 0.0:
        return 1.0 if lo <= 0 <= hi else 0.0
    if p >= 1.0:
        return 1.0 if lo <= n <= hi else 0.0
    base, lp, lq = lgamma(n + 1), log(p), log1p(-p)
    return min(1.0, sum(exp(base - lgamma(i + 1) - lgamma(n - i + 1) + i * lp + (n - i) * lq)
                        for i in range(lo, hi + 1)))


def binom_cdf(k, n, p):
    """P(X <= k)."""
    return _pmf_sum(0, min(k, n), n, p)


def cp_bound(k, n, conf, side):
    """One-sided Clopper-Pearson bound with confidence conf; side is "lower" or "upper"."""
    if side not in ("lower", "upper") or not (0 <= k <= n and n > 0 and 0 < conf < 1):
        raise ValueError("bad arguments")
    lower = side == "lower"
    if k == (0 if lower else n):
        return 0.0 if lower else 1.0
    lo, hi = 0.0, 1.0
    for _ in range(50):  # bisection on p
        mid = (lo + hi) / 2
        tail = _pmf_sum(k, n, n, mid) if lower else _pmf_sum(0, k, n, mid)
        if (tail < 1 - conf) == lower:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2


def cp_interval(k, n, conf):
    """Two-sided Clopper-Pearson interval (low, high)."""
    side_conf = 1 - (1 - conf) / 2
    return cp_bound(k, n, side_conf, "lower"), cp_bound(k, n, side_conf, "upper")


def mcnemar_exact_p(b, c):
    """Two-sided exact McNemar p-value from the discordant counts b and c."""
    return min(1.0, 2 * binom_cdf(min(b, c), b + c, 0.5))
