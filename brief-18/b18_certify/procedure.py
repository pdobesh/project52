"""The certificate: exact binomial tests of the cut-offs in a fixed order.

Why no correction for six tests is needed: a bad policy requires that the first cut-off in the order
whose true error rate is at least X is accepted, and that happens with probability at most delta.
This needs cut-offs and an order fixed without the calibration labels, independent tasks, one look,
and the stop at the first failure. It does not need nested cut-offs or a rising error rate.

What is certified is "the error rate is at most X". The printed upper bound of the chosen cut-off
belongs to that cut-off alone and is not adjusted for the choice.
"""

from collections.abc import Iterable, Mapping, Sequence

from b18_certify.stats import binom_cdf, cp_bound


def count_passes(
    scores: Mapping[str, float], wrong: Mapping[str, bool], cutoffs: Iterable[float]
) -> list[tuple[float, int, int]]:
    """(cut-off, automated tasks m, wrong ones among them k) for every cut-off, strict to loose."""
    cutoffs = list(cutoffs)
    if not cutoffs or any(value != value for value in cutoffs):
        raise ValueError("cut-offs are missing or not numbers")
    if any(loose > strict for strict, loose in zip(cutoffs, cutoffs[1:])):
        raise ValueError("cut-offs must run from strict to loose")
    if scores.keys() != wrong.keys():
        raise ValueError("scores and errors do not cover the same tasks")
    if any(value != value for value in scores.values()):
        raise ValueError("a score is not a number")
    counts = []
    for cutoff in cutoffs:
        passed = [task for task, score in scores.items() if score >= cutoff]
        counts.append((cutoff, len(passed), sum(bool(wrong[task]) for task in passed)))
    return counts


def certify_counts(
    counts: Sequence[tuple[float, int, int]], n: int, x: float = 0.10, delta: float = 0.05
) -> dict:
    """The procedure on counts. Accept while p <= delta, stop at the first failure.

    A step after the stop is only described: `tested` is False and `p` is None.
    """
    if not (0 < x < 1 and 0 < delta < 1):
        raise ValueError("x and delta must lie strictly between 0 and 1")
    steps, chosen, running = [], None, True
    for cutoff, m, k in counts:
        if not 0 <= k <= m <= n:
            raise ValueError("0 <= k <= m <= n is required")
        p = binom_cdf(k, m, x) if running else None  # m = 0 gives p = 1: a failure
        accepted = running and p <= delta
        upper = cp_bound(k, m, 1 - delta, "upper")
        steps.append(
            {"cutoff": cutoff, "m": m, "k": k, "p": p, "accepted": accepted, "upper": upper,
             "tested": running}
        )
        if accepted:
            chosen = {"cutoff": cutoff, "m": m, "k": k, "upper": upper}
        running = accepted
    return {"n": n, "x": x, "delta": delta, "steps": steps, "chosen": chosen}


def certify(
    scores: Mapping[str, float],
    wrong: Mapping[str, bool],
    cutoffs: Iterable[float],
    x: float = 0.10,
    delta: float = 0.05,
) -> dict:
    """`chosen` is the last accepted cut-off, or None: nothing certified, escalate everything."""
    return certify_counts(count_passes(scores, wrong, cutoffs), len(scores), x, delta)


def naive_choice(counts: Iterable[tuple[float, int, int]], x: float = 0.10) -> dict | None:
    """Negative control: the loosest cut-off whose observed error share is at most X, no stop."""
    chosen = None
    for cutoff, m, k in counts:
        if m and k <= x * m + 1e-9:  # 80 of 800 is a share of 0.10
            chosen = {"cutoff": cutoff, "m": m, "k": k}
    return chosen
