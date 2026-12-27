"""Golden gate (plan step 13): direct calls of the new version on 200 golden tasks."""
import json
from pathlib import Path

from b17_stats import binom_cdf

from .common import FUNCTION, InvokeError

ALPHA = 0.01


def read_golden_ids(path):
    ids = [line.strip() for line in Path(path).read_text(encoding="utf-8").splitlines()]
    ids = [i for i in ids if i]
    if len(set(ids)) != len(ids):
        raise ValueError("duplicate golden ids")
    return ids


def read_golden_labels(labels_path, golden_ids):
    """The only reader of calibration labels in Brief 17: golden rows only."""
    wanted = set(golden_ids)
    found = {}
    with open(labels_path, encoding="utf-8") as handle:
        for line in handle:
            row = json.loads(line)
            if row["task_id"] in wanted:
                found[row["task_id"]] = row["label_observed"]
    if set(found) != wanted:
        raise ValueError("labels missing for golden ids")
    return found


def threshold(n, p0, alpha=ALPHA):
    """Largest k with P(Bin(n, p0) <= k) <= alpha; -1 when there is none."""
    low, high = -1, n
    while low < high:
        mid = (low + high + 1) // 2
        if binom_cdf(mid, n, p0) <= alpha:
            low = mid
        else:
            high = mid - 1
    return low


def choose_p0(candidate, approved=None):
    """p0 from the approved model's manifest if it has the same task set (D3)."""
    source = candidate
    if approved and approved.get("taskset_sha256") == candidate["taskset_sha256"]:
        source = approved
    metrics = source["metrics"]
    return metrics["oof_correct"] / metrics["oof_n"], source["artefact_sha256"]


def evaluate(lambda_, version, artefact_sha256, tasks, labels, p0, source="replay"):
    """Send the golden tasks one at a time; stop at the first disqualifying answer."""
    n = len(tasks)
    k = threshold(n, p0)
    result = {"passed": False, "reason": None, "n": n, "k": k, "p0": p0, "correct": 0}
    if n == 0 or set(labels) != {task["task_id"] for task in tasks}:
        raise ValueError("golden tasks and labels do not match")
    for task in tasks:
        try:
            response = lambda_.invoke(FUNCTION, version, {"source": source, "tasks": [task]})
            rows = response["results"]
        except InvokeError:
            return dict(result, reason="invocation_error")
        if len(rows) != 1 or rows[0]["task_id"] != task["task_id"]:
            return dict(result, reason="bad_response")
        row = rows[0]
        if row["fallback"]:
            return dict(result, reason="fallback")
        if response["executed_version"] != version or row["executed_version"] != version:
            return dict(result, reason="wrong_version")
        if row["artefact_sha256"] != artefact_sha256:
            return dict(result, reason="wrong_artefact")
        result["correct"] += row["pred"] == labels[task["task_id"]]
    if result["correct"] <= k:
        return dict(result, reason="too_few_correct")
    return dict(result, passed=True)
