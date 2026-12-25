"""The analysis fixed by plan/analysis-plan-v1.yaml, for the suites ab, aa and pilot.

    python -m analysis.planned ab results/b16-ab.ndjson --rules results/b16-ab-rules.ndjson
    python -m analysis.planned aa results/b16-aa.ndjson
    python -m analysis.planned pilot results/b16-pilot.ndjson

Prints JSON, or writes it with --out. One call reads rows of one source; simulated and measured rows
are never compared. A test of the analysis runs it on the simulated set evalruns-v1:

    python -m analysis.planned ab fixtures/labsim/v1/evalruns-v1/data/<file> --tasks fixtures/labsim/v1/evalruns-v1/tasks.ndjson
"""
import argparse
import json
import math
import sys
from decimal import Decimal
from pathlib import Path

from evals.sequential import replay
from evalstats import cp_interval, design_effect, icc, t_interval, task_outcomes
from plan.planfile import load_plan, plan_sha256, planned_order


class PlanMismatch(ValueError):
    """The rows do not belong to this plan."""


def read_rows(path) -> list[dict]:
    return [json.loads(line) for line in Path(path).read_text(encoding="utf-8").splitlines() if line]


def check_rows(plan: dict, rows: list[dict], suite: str) -> str:
    """Return the one source of the rows. Measured rows must carry the hashes of the plan."""
    if not rows:
        raise ValueError("no rows")
    sources = {row["source"] for row in rows}
    if len(sources) != 1:
        raise ValueError("rows of different sources are never compared")
    source = sources.pop()
    if len({row["suite_id"] for row in rows}) != 1:
        raise ValueError("rows of more than one suite")
    if source == "measured":
        expected = {
            "suite_id": suite,
            "plan_sha256": plan_sha256(plan),
            "taskset_sha256": plan["taskset"]["taskset_sha256"],
        }
        for field, value in expected.items():
            if any(row[field] != value for row in rows):
                raise PlanMismatch(f"{field} of the rows is not the one of the plan")
        for field in ("run_id", "config_hash"):
            if len({row[field] for row in rows}) != 1:
                raise PlanMismatch(f"the rows have more than one {field}")
    task_outcomes(rows)  # raises on a row without a task and on a duplicate
    return source


def _finite(value):
    return None if math.isnan(value) else round(float(value), 6)


def _count(passed: int, n: int) -> dict:
    return {
        "passed": passed,
        "tasks": n,
        "interval": [round(x, 6) for x in cp_interval(passed, n)],
        "interval_function": "cp_interval",
    }


def _guards(plan: dict, rows: list[dict], n_tasks: int) -> dict:
    prices = plan["guard_metrics"]
    usd = sum(
        row["input_tokens"] * Decimal(prices["price_usd_per_million_input_tokens"])
        + row["output_tokens"] * Decimal(prices["price_usd_per_million_output_tokens"])
        for row in rows
    ) / 1_000_000
    return {
        "unparsable_answers": sum(row["violation"] for row in rows),
        "no_text": sum(row["outcome"] == "no_answer" for row in rows),
        "answers": len(rows),
        "cost_per_task_usd": f"{usd / n_tasks:.8f}",
    }


def _replay(plan, rows, order, **pair) -> dict:
    result = replay(rows, order, plan["stopping_rule"]["look_every_tasks"], **pair)
    if result["tasks_used"] == 0:
        raise ValueError("no task of the planned order has both answers")
    if result["decision"] == "continue":
        result["decision"] = "incomplete"
    return result


def analyse_ab(plan, rows, order, rule_rows=None) -> dict:
    """The primary comparison. The trial number 1 of each arm counts, as planned."""
    suite = plan["primary_comparison"]["suite"]
    source = check_rows(plan, rows, suite)
    first, second = plan["primary_comparison"]["arms"]
    rows = [r for r in rows if r["arm"] in (first, second) and r["trial_no"] == 1]
    primary = _replay(plan, rows, order, first=(first, 1), second=(second, 1))
    n = primary["tasks_used"]
    used = order[:n]
    outcomes = task_outcomes(rows)
    differences = [float(outcomes[second][t][0]) - float(outcomes[first][t][0]) for t in used]
    note = ""
    if primary["decision"] == "incomplete":
        note = ", the run is not finished"
    elif n < len(order):
        note = ", biased by the early stop"
    inside = set(used)
    result = {
        "source": source,
        "suite_id": rows[0]["suite_id"],
        "unit": "task",
        "primary": primary,
        "guard_metrics": {
            arm: _guards(plan, [r for r in rows if r["arm"] == arm and r["task_id"] in inside], n)
            for arm in (first, second)
        },
        "descriptive": {
            "label": "descriptive" + note,
            "difference_points": round(100 * sum(differences) / n, 2),
            "interval_points": [round(100 * x, 2) for x in t_interval(differences)],
            "interval_function": "t_interval on per-task differences",
            "pass_counts": {
                arm: _count(sum(outcomes[arm][t][0] for t in used), n) for arm in (first, second)
            },
        },
        "detectable_difference_points": plan["detectable_difference"]["points"],
        "rows_after_the_stop": sum(r["task_id"] not in inside for r in rows),
    }
    if rule_rows is not None:
        rule_source = check_rows(plan, rule_rows, suite)
        if rule_source != source:
            raise ValueError("rows of different sources are never compared")
        rules = task_outcomes(rule_rows)[plan["baseline"]["arm"]]
        if set(rules) != set(order):
            raise ValueError("the baseline must cover all planned tasks")
        result["baseline"] = {
            "label": "rules without a model, outside the primary comparison",
            "tasks_used": _count(sum(rules[t][0] for t in used), n),
            "all_tasks": _count(sum(rules[t][0] for t in order), len(order)),
        }
    return result


def analyse_aa(plan, rows, order) -> dict:
    """On how many tasks one configuration disagrees with itself."""
    source = check_rows(plan, rows, plan["aa"]["suite"])
    arm = plan["aa"]["arms"][0]
    rows = [r for r in rows if r["arm"] == arm and r["trial_no"] in (1, 2)]
    trials = task_outcomes(rows)[arm]
    if set(trials) != set(order) or any(len(t) != 2 for t in trials.values()):
        raise ValueError("the A/A run needs two answers for every planned task")
    differ = sum(t[0] != t[1] for t in trials.values())
    n = len(order)
    return {
        "source": source,
        "suite_id": rows[0]["suite_id"],
        "unit": "task",
        "disagreement": {"tasks_that_differ": differ, "tasks": n,
                         "interval": [round(x, 6) for x in cp_interval(differ, n)],
                         "interval_function": "cp_interval"},
        "negative_control": {
            "label": "the stopping rule on the second run (b) against the first (c); no comparison of prompts",
            **_replay(plan, rows, order, first=(arm, 1), second=(arm, 2)),
        },
        "guard_metrics": {arm: _guards(plan, rows, n)},
    }


def analyse_pilot(plan, rows, tasks=None) -> dict:
    """Disagreement share and trial correlation. It feeds nothing back into the plan.

    `tasks` are the IDs of the planned split; a run that does not cover all of them is refused.
    """
    source = check_rows(plan, rows, plan["pilot"]["suite"])
    first, second = plan["pilot"]["arms"]
    rows = [r for r in rows if r["arm"] in (first, second)]
    outcomes = task_outcomes(rows)
    a, b = outcomes[first], outcomes[second]
    if tasks is not None and (set(a) != set(tasks) or set(b) != set(tasks)):
        raise ValueError(f"the pilot needs all {len(set(tasks))} planned tasks, the rows of A have {len(a)}")
    wanted = plan["pilot"]["trials_per_task"]
    tasks = sorted(a)
    if set(a) != set(b) or (source == "measured" and any(len(x[t]) != wanted for x in (a, b) for t in tasks)):
        raise ValueError(f"the pilot needs {wanted} trials per task and arm")
    # The expected share for one trial per arm: the mean over all pairs of trials of a task.
    shares = []
    for t in tasks:
        p, q = sum(a[t]) / len(a[t]), sum(b[t]) / len(b[t])
        shares.append(p * (1 - q) + q * (1 - p))
    arms = {}
    for arm, values in ((first, a), (second, b)):
        matrix = [values[t] for t in tasks]
        arms[arm] = {
            "mean_pass_rate_over_tasks": round(sum(sum(m) / len(m) for m in matrix) / len(tasks), 6),
            "tasks_with_mixed_trials": sum(0 < sum(m) < len(m) for m in matrix),
            "trial_correlation": _finite(icc(matrix)),
            "design_effect": _finite(design_effect(matrix)),
            **_guards(plan, [r for r in rows if r["arm"] == arm], len(tasks)),
        }
    return {
        "source": source,
        "suite_id": rows[0]["suite_id"],
        "unit": "task",
        "tasks": len(tasks),
        "disagreement_share": round(sum(shares) / len(shares), 6),
        "disagreement_interval": [round(x, 6) for x in t_interval(shares)],
        "interval_function": "t_interval on per-task shares",
        "arms": arms,
        "use": "estimates only; the stopping rule and the prompts stay as planned",
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="The planned analysis of Brief 16.")
    parser.add_argument("suite", choices=("ab", "aa", "pilot"))
    parser.add_argument("rows", type=Path)
    parser.add_argument("--rules", type=Path, help="rows of the rule baseline (only ab)")
    parser.add_argument("--tasks", type=Path, help="simulated rows only: task lines that give the order")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args(argv)
    if args.rules and args.suite != "ab":
        parser.error("--rules belongs to ab")
    plan = load_plan()
    rows = read_rows(args.rows)
    if args.suite == "pilot":
        tasks = None
        if {r["source"] for r in rows} == {"measured"}:
            from evals.grading import load_tasks
            from plan.planfile import ROOT

            tasks = load_tasks(ROOT / plan["taskset"]["path"], plan["pilot"]["split"])
        result = analyse_pilot(plan, rows, tasks)
    else:
        if {r["source"] for r in rows} == {"sim"}:
            if not args.tasks:
                parser.error("simulated rows need --tasks")
            present = {r["task_id"] for r in rows}
            order = [t["task_id"] for t in read_rows(args.tasks) if t["task_id"] in present]
        else:
            from evals.grading import load_tasks
            from plan.planfile import ROOT

            order = planned_order(plan, load_tasks(ROOT / plan["taskset"]["path"], "test"))
        if args.suite == "ab":
            result = analyse_ab(plan, rows, order, read_rows(args.rules) if args.rules else None)
        else:
            result = analyse_aa(plan, rows, order)
    text = json.dumps(result, indent=2, sort_keys=True, allow_nan=False) + "\n"
    if args.out:
        args.out.write_bytes(text.encode())
    else:
        print(text, end="")
    return 0


if __name__ == "__main__":
    sys.exit(main())
