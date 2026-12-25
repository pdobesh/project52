"""Exact binomial helpers, standard library only.

The argument names follow `brief-16/contracts/stats-golden-v1.json`. This brief keeps its own
helper and does not import `evalstats`.
"""

from math import exp, fsum, lgamma, log, log1p


def _check_count(name: str, value: int) -> None:
    if isinstance(value, bool) or not hasattr(value, "__index__"):
        raise TypeError(f"{name} must be an integer")


def binom_cdf(k: int, n: int, p: float) -> float:
    """P(Bin(n, p) <= k). Summed over logarithms, so (1 - p)**n cannot underflow early."""
    _check_count("k", k)
    _check_count("n", n)
    if n < 0:
        raise ValueError("n must not be negative")
    if not 0.0 <= p <= 1.0:
        raise ValueError("p must lie in [0, 1]")
    if k < 0:
        return 0.0
    if k >= n or p == 0.0:
        return 1.0
    if p == 1.0:
        return 0.0
    log_p, log_q, log_n = log(p), log1p(-p), lgamma(n + 1)
    total = fsum(
        exp(log_n - lgamma(i + 1) - lgamma(n - i + 1) + i * log_p + (n - i) * log_q)
        for i in range(k + 1)
    )
    return min(1.0, total)


def cp_bound(k: int, n: int, conf: float = 0.95, side: str = "upper") -> float:
    """Exact one-sided Clopper-Pearson bound for k of n. With n = 0 nothing is known: 1 or 0."""
    _check_count("k", k)
    _check_count("n", n)
    if not 0 <= k <= n:
        raise ValueError("0 <= k <= n is required")
    if not 0.0 < conf < 1.0:
        raise ValueError("conf must lie strictly between 0 and 1")
    if side == "lower":
        return 1.0 - cp_bound(n - k, n, conf, "upper")
    if side != "upper":
        raise ValueError("side must be 'upper' or 'lower'")
    if k == n:
        return 1.0
    alpha, low, high = 1.0 - conf, 0.0, 1.0
    while True:
        middle = (low + high) / 2
        if middle in (low, high):
            return high  # the outer end of the bracket, the safe side
        if binom_cdf(k, n, middle) > alpha:
            low = middle
        else:
            high = middle


def cp_interval(k: int, n: int, conf: float = 0.95) -> tuple[float, float]:
    """Exact two-sided Clopper-Pearson interval: two one-sided bounds at half the error each."""
    one_sided = 1.0 - (1.0 - conf) / 2
    return cp_bound(k, n, one_sided, "lower"), cp_bound(k, n, one_sided, "upper")


def mcnemar_exact_p(b: int, c: int) -> float:
    """Two-sided exact McNemar p-value from the two counts of discordant tasks."""
    _check_count("b", b)
    _check_count("c", c)
    if b < 0 or c < 0:
        raise ValueError("counts must not be negative")
    return min(1.0, 2.0 * binom_cdf(min(b, c), b + c, 0.5))
