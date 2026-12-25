"""The stopping rule of the paired comparison: look after every 10 tasks, at most 200."""

from fractions import Fraction
from functools import lru_cache
from math import comb, exp, log

import numpy as np

DECISIONS = ("continue", "B", "no_difference", "no_decision")
LOOK_EVERY = 10
MAX_TASKS = 200
E_STOP = 20
FUTILITY_STOP = 0.105


def _check(b, c):
    if b < 0 or c < 0:
        raise ValueError("counts must not be negative")
    return int(b), int(c)


def e_value(b, c):
    """E = 2^(b+c+1) * integral of t^b (1-t)^c from 0.5 to 1, from exact integers.

    b counts tasks where only B is correct, c tasks where only A is. With n = b + c the integral is
    B(b+1, c+1) * P(Bin(n+1, 1/2) <= b), and B(b+1, c+1) = 1 / ((n+1) * C(n, b)), so the powers of
    two cancel.
    """
    b, c = _check(b, c)
    n = b + c
    return float(Fraction(sum(comb(n + 1, j) for j in range(b + 1)), (n + 1) * comb(n, b)))


def futility(b, c):
    """Likelihood ratio (0.714/0.5)^b * (0.286/0.5)^c of the design point against no difference."""
    b, c = _check(b, c)
    return exp(b * log(0.714 / 0.5) + c * log(0.286 / 0.5))


@lru_cache(maxsize=1)
def _verdicts():
    """Index into DECISIONS at a look before the last task, for all b + c <= 200."""
    table = np.zeros((MAX_TASKS + 1, MAX_TASKS + 1), dtype=np.int8)
    for n in range(MAX_TASKS + 1):
        cumulated = 0
        for b in range(n + 1):
            cumulated += comb(n + 1, b)
            if cumulated >= E_STOP * (n + 1) * comb(n, b):
                table[b, n - b] = 1
            elif futility(b, n - b) <= FUTILITY_STOP:
                table[b, n - b] = 2
    return table


def decide_many(b, c, n_tasks):
    """Vectorised decide; returns indices into DECISIONS. Arguments broadcast."""
    b, c, n_tasks = np.broadcast_arrays(b, c, n_tasks)
    if any(a.dtype.kind not in "iu" for a in (b, c, n_tasks)):
        raise TypeError("counts must be integers")
    if np.any(b < 0) or np.any(c < 0) or np.any(b + c > n_tasks) or np.any(n_tasks > MAX_TASKS):
        raise ValueError("need b, c >= 0 and b + c <= n_tasks <= 200")
    verdict = np.where(n_tasks % LOOK_EVERY == 0, _verdicts()[b, c], 0)
    return np.where((n_tasks == MAX_TASKS) & (verdict == 0), 3, verdict)


def decide(b, c, n_tasks):
    """Decision after n_tasks tasks; "continue" between two looks, "no_decision" only at 200."""
    return DECISIONS[int(decide_many(b, c, n_tasks))]
