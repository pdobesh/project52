"""Operating characteristics of the stopping rule at the design point of the plan.

    python -m plan.stopping_oc [--runs 100000] [--out plan/stopping-oc.json]

Two independent ways: a simulation that draws tasks, and the exact distribution of (b, c). Both use
evalstats.decide_many, the rule of the live suite. The numbers of the brief are printed beside them.
This tests the rule under assumed rates. It says nothing about the prompts.
"""
import argparse
import json
from pathlib import Path

import numpy as np

from evalstats import DECISIONS, decide_many
from plan.planfile import ROOT, load_plan

SEED = 20270116


def cases(plan: dict) -> dict[str, tuple[float, float]]:
    """{name: (P(only B correct), P(only A correct))} for one task."""
    point = plan["design_point"]
    share = point["disagreement"]
    gain = point["pass_rate_b"] - point["pass_rate_a"]
    split = lambda d: ((share + d) / 2, (share - d) / 2)  # noqa: E731
    lower = point["gain_10_points"]["disagreement"]
    split_lower = ((lower + 0.10) / 2, (lower - 0.10) / 2)
    return {
        "no_difference": split(0.0),
        "design_gain": split(gain),
        "gain_10_points": split(0.10),
        "gain_10_points_lower_disagreement": split_lower,
    }


def simulate(p_b: float, p_c: float, runs: int, rng, max_tasks: int, look: int) -> dict:
    u = rng.random((runs, max_tasks))
    looks = np.arange(look, max_tasks + 1, look)
    b = np.cumsum(u < p_b, axis=1)[:, looks - 1]
    c = np.cumsum((u >= p_b) & (u < p_b + p_c), axis=1)[:, looks - 1]
    verdict = decide_many(b, c, np.broadcast_to(looks, b.shape))
    first = np.argmax(verdict != 0, axis=1)
    final = verdict[np.arange(runs), first]
    out = {f"stopped_{name}": int(np.sum(final == i)) for i, name in enumerate(DECISIONS) if i}
    out["mean_tasks"] = round(float(looks[first].mean()), 2)
    return out


def exact(p_b: float, p_c: float, max_tasks: int, look: int) -> dict:
    grid_b, grid_c = np.indices((max_tasks + 1, max_tasks + 1))
    alive = np.zeros((max_tasks + 1, max_tasks + 1))
    alive[0, 0] = 1.0
    total, tasks = np.zeros(len(DECISIONS)), 0.0
    for n in range(1, max_tasks + 1):
        step = alive * (1 - p_b - p_c)
        step[1:, :] += alive[:-1, :] * p_b
        step[:, 1:] += alive[:, :-1] * p_c
        alive = step
        if n % look:
            continue
        inside = grid_b + grid_c <= n
        verdict = np.zeros_like(grid_b)
        verdict[inside] = decide_many(grid_b[inside], grid_c[inside], np.full(int(inside.sum()), n))
        for i in range(1, len(DECISIONS)):
            mass = alive[verdict == i].sum()
            total[i] += mass
            tasks += n * mass
        alive = np.where(verdict == 0, alive, 0.0)
    out = {f"p_{name}": round(float(total[i]), 5) for i, name in enumerate(DECISIONS) if i}
    out["mean_tasks"] = round(float(tasks), 2)
    return out


def study(plan: dict, runs: int) -> dict:
    rule, point = plan["stopping_rule"], plan["design_point"]
    rng = np.random.Generator(np.random.PCG64(SEED))
    result = {"schema": "stopping-oc/v1", "source": "sim", "seed": SEED, "runs": runs, "cases": {}}
    for name, (p_b, p_c) in cases(plan).items():
        args = (rule["max_tasks"], rule["look_every_tasks"])
        result["cases"][name] = {
            "p_only_b": round(p_b, 6),
            "p_only_a": round(p_c, 6),
            "simulated": simulate(p_b, p_c, runs, rng, *args),
            "exact": exact(p_b, p_c, *args),
        }
    result["brief"] = {
        "no_difference": {"p_B": point["false_positive_rate"], "mean_tasks": point["mean_tasks_no_difference"]},
        "design_gain": {"p_B": point["power"], "mean_tasks": point["mean_tasks_b_better"]},
        "gain_10_points": {"p_B": point["gain_10_points"]["power"]},
        "gain_10_points_lower_disagreement": {"p_B": point["gain_10_points"]["power"]},
    }
    return result


def main(argv=None) -> None:
    parser = argparse.ArgumentParser(description="Operating characteristics of the stopping rule.")
    parser.add_argument("--runs", type=int, default=100_000)
    parser.add_argument("--out", type=Path, default=ROOT / "plan" / "stopping-oc.json")
    args = parser.parse_args(argv)
    result = study(load_plan(), args.runs)
    args.out.write_bytes((json.dumps(result, indent=2, sort_keys=True) + "\n").encode())
    for name, case in result["cases"].items():
        sim, true, brief = case["simulated"], case["exact"], result["brief"][name]
        print(f"{name}: stop for B {sim['stopped_B']} of {args.runs}, exact {true['p_B']}, "
              f"brief {brief['p_B']}; mean tasks {sim['mean_tasks']}, exact {true['mean_tasks']}, "
              f"brief {brief.get('mean_tasks', 'not given')}")


if __name__ == "__main__":
    main()
