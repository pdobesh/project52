import json
from pathlib import Path

import pytest

from b19_score import stats

GOLDEN = Path(__file__).resolve().parents[2] / "brief-16" / "contracts" / "stats-golden-v1.json"
FUNCTIONS = ("cp_interval", "cp_bound", "binom_cdf")
CASES = [c for c in json.loads(GOLDEN.read_text(encoding="utf-8"))["cases"] if c["fn"] in FUNCTIONS]


def test_golden_has_all_three_functions():
    assert {c["fn"] for c in CASES} == set(FUNCTIONS)


@pytest.mark.parametrize("case", CASES, ids=[c["id"] for c in CASES])
def test_golden(case):
    got = getattr(stats, case["fn"])(**case["args"])
    assert got == pytest.approx(case["expect"], abs=case["tol"], rel=0)


@pytest.mark.parametrize("k, n", [(-1, 5), (6, 5), (0, 0)])
def test_bad_counts(k, n):
    with pytest.raises(ValueError):
        stats.cp_bound(k, n)
