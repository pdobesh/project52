"""Grading: the only code of the live suites that opens the labels, and only after the answer came."""

import hashlib
import json
from pathlib import Path

from b18_live.request import ABSTAIN, parse


def _checked(folder: Path, name: str) -> list[dict]:
    body = (folder / name).read_bytes()
    sums = (folder / "SHA256SUMS").read_text(encoding="utf-8").splitlines()
    if f"{hashlib.sha256(body).hexdigest()}  {name}" not in sums:
        raise ValueError(f"{name} does not match SHA256SUMS")
    return [json.loads(line) for line in body.decode("utf-8").splitlines()]


def load_tasks(folder) -> list[dict]:
    return _checked(Path(folder), "tasks.ndjson")


def load_labels(folder) -> dict[str, dict]:
    return {row["task_id"]: row for row in _checked(Path(folder), "labels.ndjson")}


class Grader:
    """Knows the labels of the given tasks. No method returns a label."""

    def __init__(self, folder, task_ids):
        labels = load_labels(folder)
        if set(task_ids) - labels.keys():
            raise ValueError("a task has no label")
        self._labels = {task: labels[task] for task in task_ids}

    def rows(self, task: dict, response: dict | None, cost) -> list[dict]:
        """One result row and one prediction row. Neither holds text of the answer.

        `response` is None when the model produced a tool call that Bedrock could not read; no
        tokens are reported then. An `ambiguous` task is wrong whatever the answer, as in step 2.
        """
        pred = ABSTAIN if response is None else parse(response)
        label = self._labels[task["task_id"]]
        correct = pred == label["label_observed"] and not label["ambiguous"]
        usage = (response or {}).get("usage") or {"inputTokens": 0, "outputTokens": 0}
        latency = ((response or {}).get("metrics") or {}).get("latencyMs")
        unreadable = pred == ABSTAIN
        return [
            {
                "arm": "llm",
                "outcome": "correct" if correct else "no_answer" if unreadable else "wrong",
                "is_correct": correct,
                "violation": unreadable,
                "input_tokens": usage["inputTokens"],
                "output_tokens": usage["outputTokens"],
                "cost_usd": cost(usage["inputTokens"], usage["outputTokens"]),
                "latency_ms": None if latency is None else float(latency),
            },
            {"split": task["split"], "arm": "llm", "pred": pred, "p": None, "p_max": None},
        ]
