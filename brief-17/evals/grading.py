"""Grading: the only code of the live suites that opens the labels."""
import hashlib
import json
from pathlib import Path


def _checked(folder, name: str) -> str:
    """The file as text, only if its hash is the one of SHA256SUMS, which the plan pins."""
    body = (Path(folder) / name).read_bytes()
    sums = (Path(folder) / "SHA256SUMS").read_text(encoding="utf-8").splitlines()
    if f"{hashlib.sha256(body).hexdigest()}  {name}" not in sums:
        raise ValueError(f"{name} does not match SHA256SUMS")
    return body.decode("utf-8")


def load_tasks(taskset_dir, split) -> dict[str, dict]:
    """{task_id: task line} of one split."""
    lines = _checked(taskset_dir, "tasks.ndjson").splitlines()
    return {row["task_id"]: row for row in map(json.loads, lines) if row["split"] == split}


class Grader:
    """Holds the observed labels of the given tasks. No method returns a label."""

    def __init__(self, taskset_dir, task_ids):
        lines = _checked(taskset_dir, "labels.ndjson").splitlines()
        rows = {row["task_id"]: row for row in map(json.loads, lines)}
        self._labels = {t: rows[t]["label_observed"] for t in task_ids}

    def is_correct(self, task_id: str, name) -> bool:
        return name is not None and name == self._labels[task_id]


class TaskOutcomes(dict):
    """{task_id: correct} with one entry per planned task. Intervals accept nothing else."""

    missing_trials = 0


def task_outcomes(rows, task_ids, trials: int) -> TaskOutcomes:
    """Majority over the trials of each task. A missing trial counts as not correct."""
    seen = {}
    for row in rows:
        key = (row["task_id"], row["trial_no"])
        if key in seen:
            raise ValueError("two rows for one task and trial: one arm and one suite at a time")
        if row["task_id"] not in task_ids or not 1 <= row["trial_no"] <= trials:
            raise ValueError("a row outside the planned tasks or trials")
        seen[key] = bool(row["is_correct"])
    outcomes = TaskOutcomes()
    for task_id in task_ids:
        votes = [seen.get((task_id, t)) for t in range(1, trials + 1)]
        outcomes[task_id] = sum(bool(v) for v in votes) > trials // 2
        outcomes.missing_trials += votes.count(None)
    return outcomes


def correct_interval(outcomes, conf=0.95):
    """(k, n, (low, high)) over tasks. Rows or pooled trials are refused."""
    if not isinstance(outcomes, TaskOutcomes):
        raise TypeError("an interval is computed over tasks, not over trial rows")
    from b17_stats import cp_interval

    k, n = sum(outcomes.values()), len(outcomes)
    return k, n, cp_interval(k, n, conf)
