"""Prompts A and B, and the strict parser of the answer.

This module sees task lines and nothing else. It must never import the grading, the rules or the
simulator, and never open a label file or dgp.yaml (tests/test_evals_leak.py).
"""
import hashlib
import json
from pathlib import Path

PROMPT_DIR = Path(__file__).resolve().parent / "prompts"
ARMS = ("A", "B")

# Alphabetical, so that the list does not repeat the published order by frequency.
CLASSES = (
    "cpu_saturation",
    "crash_loop",
    "error_burst",
    "latency_regression",
    "memory_leak",
    "queue_lag",
)

# The fields of the task line that a prompt receives, in this order. Left out on purpose:
# task_id, group_id, split, variant_no: bookkeeping; they could only leak or act as noise.
# ts: it orders streams and says nothing about one incident.
# f_01 to f_06: a fingerprint of the group without class signal (ds-interfaces-v1.md, section 4);
#   it exists for the leakage drill, and prompt B would have to explain fields that mean nothing.
FIELDS = ("service", "summary") + tuple(f"x_{i:02d}" for i in range(1, 11))

BLOCK_START = "<guide>\n"
BLOCK_END = "</guide>\n\n"


def template(arm: str) -> str:
    if arm not in ARMS:
        raise ValueError(f"unknown arm: {arm}")
    return (PROMPT_DIR / f"prompt-{arm.lower()}.txt").read_bytes().decode("utf-8")


def prompt_sha256(arm: str) -> str:
    return hashlib.sha256(template(arm).encode("utf-8")).hexdigest()


def task_json(task: dict) -> str:
    parts = []
    for name in FIELDS:
        value = task[name]
        text = f"{value:.6f}" if name.startswith("x_") else json.dumps(value)
        parts.append(f'"{name}": {text}')
    return "{" + ", ".join(parts) + "}"


def render(arm: str, task: dict) -> str:
    return template(arm).replace("{{TASK}}", task_json(task))


def request(arm: str, task: dict, model_id: str, inference: dict) -> dict:
    """Keyword arguments of one Converse call."""
    return {
        "modelId": model_id,
        "messages": [{"role": "user", "content": [{"text": render(arm, task)}]}],
        "inferenceConfig": dict(inference),
    }


def answer_text(response: dict) -> str:
    content = response.get("output", {}).get("message", {}).get("content", [])
    return "".join(block["text"] for block in content if "text" in block)


def parse_answer(text: str) -> str | None:
    """The class name, or None for anything but one JSON object {"fault_class": <class>}."""
    def pairs(items):
        if len(items) != 1:
            raise ValueError("exactly one key expected")
        return dict(items)

    try:
        value = json.loads(text, object_pairs_hook=pairs)
    except (ValueError, RecursionError):
        return None
    if not isinstance(value, dict):
        return None
    name = value.get("fault_class")
    return name if isinstance(name, str) and name in CLASSES else None
