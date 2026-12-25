"""Writes contracts/stats-golden-v1.json.

    python evalstats/make_golden.py [output file]

The reference is exact rational arithmetic from the standard library. It uses neither evalstats
nor scipy, so an error in those cannot reach the file.
"""

import json
import sys
from fractions import Fraction
from math import comb
from pathlib import Path

OUTPUT = Path(__file__).resolve().parents[1] / "contracts" / "stats-golden-v1.json"
DIGITS = 10
TOL = 1e-6


def cdf(k, n, p):
    """P(X <= k) for p = a/q: integers over q^n, one division at the end."""
    p = Fraction(p)
    a, q = p.numerator, p.denominator
    return Fraction(sum(comb(n, j) * a**j * (q - a) ** (n - j) for j in range(k + 1)), q**n)


def bound(k, n, tail, side):
    """The p at which the tail probability of the observed count equals `tail`, by bisection."""
    if (side, k) in (("lower", 0), ("upper", n)):
        return Fraction(0 if side == "lower" else 1)
    low, high = Fraction(0), Fraction(1)
    for _ in range(45):
        mid = (low + high) / 2
        # The upper tail grows with p, the lower tail falls.
        above = 1 - cdf(k - 1, n, mid) > tail if side == "lower" else cdf(k, n, mid) < tail
        low, high = (low, mid) if above else (mid, high)
    return (low + high) / 2


def number(value):
    return round(float(value), DIGITS)


def case(name, fn, args, expect, tol=TOL):
    return {"args": args, "expect": expect, "fn": fn, "id": name, "tol": tol}


def label(prefix, conf):
    return prefix if conf == "0.95" else f"{prefix}-conf{conf[2:]}"


def interval_case(k, n, conf="0.95"):
    tail = (1 - Fraction(conf)) / 2
    expect = [number(bound(k, n, tail, side)) for side in ("lower", "upper")]
    tol = TOL
    if (k, n, conf) == (0, 30, "0.95"):  # the example of ds-interfaces-v1.md, as printed there
        expect, tol = [round(x, 4) for x in expect], 0.0001
    args = {"conf": float(conf), "k": k, "n": n}
    return case(label(f"cp-{k}-{n}", conf), "cp_interval", args, expect, tol)


def bound_case(k, n, side, conf="0.95"):
    expect = number(bound(k, n, 1 - Fraction(conf), side))
    args = {"conf": float(conf), "k": k, "n": n, "side": side}
    return case(label(f"bound-{side}-{k}-{n}", conf), "cp_bound", args, expect)


def mcnemar_case(b, c):
    p = min(Fraction(1), 2 * cdf(min(b, c), b + c, Fraction(1, 2)))
    return case(f"mcnemar-{b}-{c}", "mcnemar_exact_p", {"b": b, "c": c}, number(p))


def binom_case(k, n, p):
    return case(f"binom-{k}-{n}-p{p}", "binom_cdf", {"k": k, "n": n, "p": float(p)}, number(cdf(k, n, p)))


def build():
    intervals = [(0, 30), (30, 30), (0, 1), (1, 1), (0, 200), (200, 200), (7, 15), (15, 15)]
    intervals += [(1, 30), (29, 30), (50, 100), (90, 100), (170, 200), (285, 300)]
    lower = [(0, 30), (30, 30), (27, 30), (28, 30), (53, 60), (54, 60), (86, 100), (87, 100)]
    lower += [(169, 200), (170, 200)]
    upper = [(0, 30), (30, 30), (1, 100), (5, 200)]
    mcnemar = [(0, 0), (1, 0), (0, 5), (6, 0), (0, 8), (8, 0), (5, 5), (10, 3), (3, 10), (25, 10)]
    mcnemar += [(60, 40), (120, 80)]
    binom = [(0, 30, "0.05"), (30, 30, "0.05"), (0, 10, "0"), (9, 10, "1"), (10, 10, "1")]
    binom += [(5, 10, "0.5"), (27, 30, "0.8"), (86, 100, "0.8"), (3, 200, "0.05"), (150, 300, "0.5")]
    cases = [interval_case(k, n) for k, n in intervals]
    cases += [interval_case(7, 15, "0.9"), interval_case(45, 60, "0.99")]
    cases += [bound_case(k, n, "lower") for k, n in lower]
    cases += [bound_case(k, n, "upper") for k, n in upper]
    cases += [bound_case(95, 100, "lower", "0.99"), bound_case(5, 100, "upper", "0.99")]
    cases += [mcnemar_case(b, c) for b, c in mcnemar]
    cases += [binom_case(k, n, p) for k, n, p in binom]
    return cases


def render(cases):
    lines = ",\n".join("  " + json.dumps(c, sort_keys=True) for c in cases)
    return f'{{"cases": [\n{lines}\n],\n"schema": "stats-golden/v1"}}\n'


if __name__ == "__main__":
    target = Path(sys.argv[1]) if len(sys.argv) > 1 else OUTPUT
    target.write_text(render(build()), encoding="utf-8", newline="\n")
