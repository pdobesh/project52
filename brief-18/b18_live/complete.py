"""Is a downloaded live run complete and consistent? Offline, after brief-16/tools/pull_results.py.

    python -m b18_live.complete <llm-samples|smoke>

Reads results/b18-<suite>.ndjson and results/detail/b18-<suite>.predictions.ndjson. Exit 1 on a finding.
It needs no label. The call count in `rl-ds-budget` is checked by hand.
"""

import argparse
import json
import sys
from collections import defaultdict
from pathlib import Path

from b18_live import request
from b18_live.grading import load_tasks
from b18_live.run import PLAN_PATH, ROOT, SUITES, planned_tasks, taskset_sha256
from plan.planfile import load_plan, plan_sha256

SMOKE_MIN_READABLE = 36  # of 40; proposal, waits for the owner with the plan


def read_ndjson(path) -> list[dict]:
    return [json.loads(line) for line in Path(path).read_text(encoding="utf-8").splitlines()]


def findings(suite, results, predictions, tasks, config, plan_hash, taskset_hash) -> list[str]:
    """Differences from the planned run. `tasks` are all task lines of the task set."""
    planned = {t["task_id"]: t["split"] for t in planned_tasks(suite, config, tasks)}
    wanted = {(task, n) for task in planned for n in range(1, config["samples_per_task"] + 1)}
    found = []
    by_key = {}
    for kind, rows in (("result", results), ("prediction", predictions)):
        keys = [(row["task_id"], row["trial_no"]) for row in rows]
        if len(set(keys)) != len(keys):
            found.append(f"{kind} lines: a task and trial twice")
        if wanted - set(keys):
            found.append(f"{kind} lines: {len(wanted - set(keys))} of {len(wanted)} missing")
        if set(keys) - wanted:
            found.append(f"{kind} lines: {len(set(keys) - wanted)} not planned")
        by_key[kind] = dict(zip(keys, rows))
    same = {"arm": "llm", "config_hash": request.config_hash(config), "taskset_sha256": taskset_hash}
    only_results = {"suite_id": f"b18-{suite}", "plan_sha256": plan_hash, "source": "measured"}
    for kind, rows, fields in (
        ("result", results, {**same, **only_results}),
        ("prediction", predictions, {**same, "model_id": config["request"]["model_id"]}),
    ):
        found += [
            f"{kind} lines: unexpected {name}"
            for name, value in fields.items()
            if any(row[name] != value for row in rows)
        ]
    if len({row["run_id"] for row in results + predictions}) > 1:
        found.append("lines of more than one run")
    if any(planned.get(row["task_id"], row["split"]) != row["split"] for row in predictions):
        found.append("prediction lines: wrong split")
    for key in by_key["result"].keys() & by_key["prediction"].keys():
        unreadable = by_key["prediction"][key]["pred"] == request.ABSTAIN
        if unreadable != (by_key["result"][key]["outcome"] == "no_answer"):
            found.append("an outcome does not fit the predicted class")
            break
    return found


def smoke_findings(predictions) -> tuple[list[str], list[str]]:
    """(reasons to stop, remarks for the owner). Accuracy is not looked at."""
    readable = sum(row["pred"] != request.ABSTAIN for row in predictions)
    answers = defaultdict(set)
    for row in predictions:
        answers[row["task_id"]].add(row["pred"])
    stop = [] if readable >= SMOKE_MIN_READABLE else [f"only {readable} of {len(predictions)} answers readable"]
    remarks = []
    if all(len(named) == 1 for named in answers.values()):
        remarks.append("all samples of every task agree: the temperature may have had no effect")
    return stop, remarks


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("suite", choices=SUITES)
    suite = parser.parse_args(argv).suite
    config = request.load_config()
    folder = ROOT / config["taskset"]["path"]
    results = read_ndjson(ROOT / "results" / f"b18-{suite}.ndjson")
    predictions = read_ndjson(ROOT / "results" / "detail" / f"b18-{suite}.predictions.ndjson")
    plan_hash = plan_sha256(load_plan(PLAN_PATH))
    found = findings(suite, results, predictions, load_tasks(folder), config, plan_hash, taskset_sha256(folder))
    if suite == "smoke":
        stop, remarks = smoke_findings(predictions)
        found += stop
        for remark in remarks:
            print(f"remark: {remark}")
    print("\n".join(found) or f"complete: {len(results)} result lines, {len(predictions)} predictions")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
