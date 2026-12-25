"""Exact binomial functions: Clopper-Pearson interval and bound, McNemar, binomial CDF.

Standard library only. Names and arguments are those of brief-16/contracts/stats-golden-v1.json.
"""

from math import comb, exp, fsum, lgamma, log, log1p


def _check_count(k: int, n: int) -> None:
    if not (isinstance(k, int) and isinstance(n, int)) or n < 1 or not 0 <= k <= n:
        raise ValueError(f"need integers with n >= 1 and 0 <= k <= n, got k={k!r}, n={n!r}")


def _check_conf(conf: float) -> None:
    if not 0.0 < conf < 1.0:
        raise ValueError(f"conf must lie strictly between 0 and 1, got {conf!r}")


def _mass(first: int, last: int, n: int, p: float) -> float:
    """P(first <= X <= last) for X ~ Binomial(n, p). Terms in logarithms, so a large n does not overflow."""
    if first > last:
        return 0.0
    if p <= 0.0:
        return 1.0 if first == 0 else 0.0
    if p >= 1.0:
        return 1.0 if last == n else 0.0
    log_p, log_q, top = log(p), log1p(-p), lgamma(n + 1)
    total = fsum(exp(top - lgamma(i + 1) - lgamma(n - i + 1) + i * log_p + (n - i) * log_q)
                 for i in range(first, last + 1))
    return min(total, 1.0)


def binom_cdf(k: int, n: int, p: float) -> float:
    _check_count(k, n)
    if not 0.0 <= p <= 1.0:
        raise ValueError(f"p must lie between 0 and 1, got {p!r}")
    return 1.0 if k == n else _mass(0, k, n, p)


def _solve(rising, target: float) -> float:
    """The p in [0, 1] where the rising function reaches the target, by bisection."""
    low, high = 0.0, 1.0
    for _ in range(100):
        middle = (low + high) / 2
        if middle in (low, high):
            break
        if rising(middle) < target:
            low = middle
        else:
            high = middle
    return (low + high) / 2


def _lower(k: int, n: int, tail: float) -> float:
    if k == 0:
        return 0.0
    return _solve(lambda p: _mass(k, n, n, p), tail)


def _upper(k: int, n: int, tail: float) -> float:
    if k == n:
        return 1.0
    return _solve(lambda p: -_mass(0, k, n, p), -tail)


def cp_interval(k: int, n: int, conf: float = 0.95) -> tuple[float, float]:
    """Two-sided Clopper-Pearson interval."""
    _check_count(k, n)
    _check_conf(conf)
    tail = (1.0 - conf) / 2
    return _lower(k, n, tail), _upper(k, n, tail)


def cp_bound(k: int, n: int, conf: float, side: str) -> float:
    """One-sided Clopper-Pearson bound; side is 'lower' or 'upper'."""
    _check_count(k, n)
    _check_conf(conf)
    if side not in ("lower", "upper"):
        raise ValueError(f"side must be 'lower' or 'upper', got {side!r}")
    return (_lower if side == "lower" else _upper)(k, n, 1.0 - conf)


def mcnemar_exact_p(b: int, c: int) -> float:
    """Two-sided exact McNemar p-value from the two discordant counts."""
    if not (isinstance(b, int) and isinstance(c, int)) or b < 0 or c < 0:
        raise ValueError(f"b and c are non-negative integers, got b={b!r}, c={c!r}")
    n = b + c
    if n == 0:
        return 1.0
    return min(1.0, 2 * sum(comb(n, i) for i in range(min(b, c) + 1)) / 2**n)
