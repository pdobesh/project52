import json

import numpy as np

from evalstats import DECISIONS
from plan import stopping_oc
from plan.planfile import ROOT, load_plan


def test_simulation_agrees_with_the_exact_distribution():
    rng = np.random.Generator(np.random.PCG64(1))
    runs = 20_000
    for p_b, p_c in stopping_oc.cases(load_plan()).values():
        simulated = stopping_oc.simulate(p_b, p_c, runs, rng, 200, 10)
        exact = stopping_oc.exact(p_b, p_c, 200, 10)
        assert abs(sum(exact[f"p_{d}"] for d in DECISIONS[1:]) - 1) < 1e-4
        assert sum(simulated[f"stopped_{d}"] for d in DECISIONS[1:]) == runs
        for d in DECISIONS[1:]:
            p = exact[f"p_{d}"]
            assert abs(simulated[f"stopped_{d}"] / runs - p) < 5 * (p * (1 - p) / runs) ** 0.5 + 1e-4


def test_committed_file_matches_the_code():
    committed = json.loads((ROOT / "plan" / "stopping-oc.json").read_text(encoding="utf-8"))
    for name, (p_b, p_c) in stopping_oc.cases(load_plan()).items():
        assert committed["cases"][name]["exact"] == stopping_oc.exact(p_b, p_c, 200, 10)
