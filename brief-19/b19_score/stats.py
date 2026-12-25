"""Exact binomial helpers, tested against brief-16/contracts/stats-golden-v1.json."""

from scipy.special import bdtr, betaincinv


def cp_bound(k, n, conf=0.95, side="lower"):
    """One-sided Clopper-Pearson bound."""
    if not 0 <= k <= n or n < 1 or not 0 < conf < 1 or side not in ("lower", "upper"):
        raise ValueError("need 0 <= k <= n, n >= 1, 0 < conf < 1, side lower|upper")
    if side == "lower":
        return 0.0 if k == 0 else float(betaincinv(k, n - k + 1, 1 - conf))
    return 1.0 if k == n else float(betaincinv(k + 1, n - k, conf))


def cp_interval(k, n, conf=0.95):
    """Exact two-sided Clopper-Pearson interval."""
    tail = (1 + conf) / 2
    return cp_bound(k, n, tail, "lower"), cp_bound(k, n, tail, "upper")


def binom_cdf(k, n, p):
    """P(X <= k) for X ~ Binomial(n, p)."""
    if not 0 <= k <= n or not 0 <= p <= 1:
        raise ValueError("need 0 <= k <= n and 0 <= p <= 1")
    return float(bdtr(k, n, p))
