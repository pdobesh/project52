"""Picks the prompt from the pulled prompt-dev results by the rule of the plan.

    python -m evals.select_prompt results/<file>.ndjson ...

Writes evals/prompt-lock.json. Suite prompt-dev-00 (smoke calls) never counts.
"""
import json
import re
import sys
from pathlib import Path

from evals import grading, prompting, run_live
from evals.run_live import planfile

SUITE = re.compile(r"b17-prompt-dev-([0-9]{2})")


def select(rows, plan, task_ids) -> dict:
    """The lock content. `task_ids` are all development tasks."""
    rule, plan_hash = plan["prompt_selection"], planfile.plan_sha256(plan)
    by_number = {}
    for row in rows:
        match = SUITE.fullmatch(row.get("suite_id", ""))
        if match and int(match[1]) > 0:
            by_number.setdefault(int(match[1]), []).append(row)
    if not by_number:
        raise ValueError("no prompt-dev results")
    if sorted(by_number) != list(range(1, len(by_number) + 1)) or len(by_number) > rule["max_iterations"]:
        raise ValueError("iterations are not 1, 2, 3, ... within the limit of the plan")
    iterations, best, since_better = [], None, 0
    for number in sorted(by_number):
        name = f"prompt-{number:02d}"
        config = prompting.config_hash(name, plan)
        found = by_number[number]
        if any(r["config_hash"] != config or r["plan_sha256"] != plan_hash or r["arm"] != name for r in found):
            raise ValueError(f"{name}: rows of another prompt, configuration or plan")
        outcomes = grading.task_outcomes(found, task_ids, rule["trials"])
        if outcomes.missing_trials:
            raise ValueError(f"{name}: the iteration is not complete")
        entry = {"prompt": name, "correct": sum(outcomes.values()), "n": len(outcomes), "config_hash": config}
        iterations.append(entry)
        if best is None or entry["correct"] > best["correct"]:
            best, since_better = entry, 0
        else:
            since_better += 1
    finished = since_better >= rule["stop_after_without_improvement"] or len(iterations) >= rule["max_iterations"]
    return {"prompt": best["prompt"], "config_hash": best["config_hash"], "plan_sha256": plan_hash,
            "tuning_finished": finished, "iterations": iterations}


def main(argv) -> int:
    if not argv:
        print("usage: python -m evals.select_prompt <results.ndjson> ...", file=sys.stderr)
        return 2
    plan = planfile.load_plan()
    folder = run_live.ROOT / plan["tasksets"][run_live.TASKSET_ID]["path"]
    if planfile.problems(plan, folder):
        print("the plan is not ready: run plan/planfile.py check", file=sys.stderr)
        return 2
    rows = [json.loads(line) for path in argv
            for line in Path(path).read_text(encoding="utf-8").splitlines() if line.strip()]
    lock = select(rows, plan, list(grading.load_tasks(folder, plan["prompt_selection"]["split"])))
    run_live.LOCK_PATH.write_text(json.dumps(lock, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(f"selected {lock['prompt']}, tuning finished: {lock['tuning_finished']}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
