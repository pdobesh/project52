"""Check values of the plan. Runs under pytest or as a plain script."""
import json
import sys
from pathlib import Path

BRIEF = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BRIEF))

import b17_stats  # noqa: E402
from b17_stats import binom_cdf, cp_bound, cp_interval, mcnemar_exact_p  # noqa: E402

GOLDEN = BRIEF.parent / "brief-16" / "contracts" / "stats-golden-v1.json"


def close(got, want, tol):
    assert abs(got - want) <= tol, (got, want)


def test_cp_0_30():
    low, high = cp_interval(0, 30, 0.95)
    close(low, 0.0, 1e-4)
    close(high, 0.1157, 1e-4)


def test_cp_interval_all_successes():
    low, high = cp_interval(30, 30, 0.95)
    close(low, 1 - 0.1157, 1e-4)
    assert high == 1.0


def test_cp_bound_lower():
    close(cp_bound(28, 30, 0.95, "lower"), 0.805, 5e-4)
    close(cp_bound(27, 30, 0.95, "lower"), 0.761, 5e-4)


def test_cp_bound_edges():
    assert cp_bound(0, 30, 0.95, "lower") == 0.0
    assert cp_bound(30, 30, 0.95, "upper") == 1.0
    close(cp_bound(0, 30, 0.95, "upper"), 1 - 0.05 ** (1 / 30), 1e-9)
    close(cp_bound(30, 30, 0.95, "lower"), 0.05 ** (1 / 30), 1e-9)


def test_mcnemar():
    assert abs(mcnemar_exact_p(6, 0) - 0.03125) < 1e-12
    assert abs(mcnemar_exact_p(0, 6) - 0.03125) < 1e-12
    assert mcnemar_exact_p(0, 0) == 1.0


def test_binom_cdf():
    close(binom_cdf(157, 200, 0.85), 0.0087, 5e-5)
    close(binom_cdf(158, 200, 0.85), 0.0140, 5e-5)
    assert binom_cdf(-1, 10, 0.5) == 0.0
    close(binom_cdf(3000, 3000, 0.5), 1.0, 1e-9)
    close(binom_cdf(1500, 3001, 0.5), 0.5, 1e-9)


def test_golden():
    """Every case of stats-golden-v1.json of Brief 16; a missing or empty file fails."""
    cases = json.loads(GOLDEN.read_text(encoding="utf-8"))["cases"]
    assert {case["fn"] for case in cases} == {"binom_cdf", "cp_bound", "cp_interval",
                                              "mcnemar_exact_p"}
    for case in cases:
        got = getattr(b17_stats, case["fn"])(**case["args"])
        got = list(got) if isinstance(got, (list, tuple)) else [got]
        want = case["expect"] if isinstance(case["expect"], list) else [case["expect"]]
        assert len(got) == len(want), case["id"]
        for g, w in zip(got, want):
            close(g, w, case["tol"])


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
