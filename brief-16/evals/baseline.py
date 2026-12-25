"""Baseline without a model: the fixed rule set on the same test tasks, offline, no calls.

    python -m evals.baseline --out results/b16-ab-rules.ndjson

The rows have the suite b16-ab and the arm `rules`. They are outside the primary comparison.
"""
import argparse
import hashlib
import json
import secrets
import sys
from datetime import datetime, timezone
from pathlib import Path

from evals.grading import Grader, load_tasks
from plan.planfile import ROOT, file_sha256, load_plan, plan_sha256, planned_order, problems

RULES_FILE = ROOT / "labsim" / "triage_rules.py"


def rule_rows(plan: dict, taskset_dir, predict, run_id: str, occurred_at: str) -> list[dict]:
    """`predict` maps a task line to a class name. It never sees a label."""
    tasks = load_tasks(taskset_dir, plan["primary_comparison"]["split"])
    order = planned_order(plan, tasks)
    grader = Grader(taskset_dir, order, plan["taskset"]["label_field"])
    signals = [f for f in plan["prompt_rules"]["task_fields"] if f.startswith("x_")]
    rows = []
    for task_id in order:
        # Only the signals go in, so the rules cannot read an ID, a split or a fingerprint.
        correct = grader.is_correct(task_id, predict({f: tasks[task_id][f] for f in signals}))
        rows.append({
            "run_id": run_id,
            "suite_id": plan["primary_comparison"]["suite"],
            "task_id": task_id,
            "arm": plan["baseline"]["arm"],
            "source": "measured",
            "taskset_sha256": plan["taskset"]["taskset_sha256"],
            "plan_sha256": plan_sha256(plan),
            "config_hash": plan["baseline"]["rules_sha256"],
            "trial_no": 1,
            "outcome": "correct" if correct else "wrong",
            "is_correct": correct,
            "violation": False,
            "synthetic": True,
            "input_tokens": 0,
            "output_tokens": 0,
            "cost_usd": "0",
            "latency_ms": None,
            "occurred_at": occurred_at,
        })
    return rows


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Score the rule baseline on the test tasks.")
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args(argv)
    plan = load_plan()
    found = problems(plan)
    if plan["baseline"]["rules_sha256"] != file_sha256(RULES_FILE):
        found.append(f"rules_sha256 of the file is {file_sha256(RULES_FILE)}")
    if found:
        print("refused:\n" + "\n".join(found), file=sys.stderr)
        return 2
    from labsim import triage_rules

    now = datetime.now(timezone.utc)
    run_id = f"b16-{now:%Y%m%dT%H%M%SZ}-{secrets.token_hex(4)}"
    rows = rule_rows(plan, ROOT / plan["taskset"]["path"], triage_rules.predict, run_id,
                     f"{now:%Y-%m-%dT%H:%M:%SZ}")
    body = "".join(json.dumps(r, sort_keys=True, separators=(",", ":")) + "\n" for r in rows)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with open(args.out, "xb") as handle:  # never over an earlier result
        handle.write(body.encode())
    print(f"rules: {sum(r['is_correct'] for r in rows)} of {len(rows)} tasks, "
          f"sha256 {hashlib.sha256(body.encode()).hexdigest()}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
