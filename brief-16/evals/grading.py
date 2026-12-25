"""Grading: the only code of the live suites that opens the labels, and only after a prompt was built."""
import hashlib
import json
from pathlib import Path

from evalqueue import nova_lite_cost
from evals.prompting import CLASSES, answer_text, parse_answer


def load_tasks(taskset_dir, split) -> dict[str, dict]:
    """{task_id: task line} of one split."""
    lines = (Path(taskset_dir) / "tasks.ndjson").read_text(encoding="utf-8").splitlines()
    rows = (json.loads(line) for line in lines)
    return {row["task_id"]: row for row in rows if row["split"] == split}


class Grader:
    """Holds the observed labels of the given tasks. No method returns a label."""

    def __init__(self, taskset_dir, task_ids, label_field="label_observed"):
        folder = Path(taskset_dir)
        body = (folder / "labels.ndjson").read_bytes()
        digest = hashlib.sha256(body).hexdigest()
        sums = (folder / "SHA256SUMS").read_text(encoding="utf-8").splitlines()
        if f"{digest}  labels.ndjson" not in sums:
            raise ValueError("labels.ndjson does not match SHA256SUMS")
        rows = {row["task_id"]: row for row in map(json.loads, body.decode("utf-8").splitlines())}
        missing = [t for t in task_ids if t not in rows]
        if missing:
            raise ValueError(f"{len(missing)} task(s) without a label")
        self._labels = {t: rows[t][label_field] for t in task_ids}
        if set(self._labels.values()) - set(CLASSES):
            raise ValueError("a label is not one of the classes in the prompt")

    def is_correct(self, task_id: str, name) -> bool:
        return name is not None and name == self._labels[task_id]


def grade_response(grader: Grader, task_id: str, arm: str, response: dict) -> dict:
    """One result row for the queue. It holds no text of the answer.

    An answer outside the prescribed form is a wrong, counted answer with violation true. Its outcome
    is no_answer if the model returned no text, otherwise wrong.
    """
    text = answer_text(response)
    name = parse_answer(text)
    correct = grader.is_correct(task_id, name)
    outcome = "correct" if correct else ("wrong" if text.strip() else "no_answer")
    usage = response["usage"]
    return {
        "arm": arm,
        "outcome": outcome,
        "is_correct": correct,
        "violation": name is None,
        "input_tokens": usage["inputTokens"],
        "output_tokens": usage["outputTokens"],
        "cost_usd": nova_lite_cost(usage["inputTokens"], usage["outputTokens"]),
        "latency_ms": float(response["metrics"]["latencyMs"]),
    }
