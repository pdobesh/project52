"""Prompts, the forced tool and the strict reading of the answer.

This module sees task lines only. It never imports the grading or the rules and never opens a
label file or dgp.yaml.
"""
import hashlib
import json
from pathlib import Path

PROMPT_DIR = Path(__file__).resolve().parent / "prompts"

# Alphabetical, so the list does not repeat the order of the priors.
CLASSES = (
    "cpu_saturation",
    "crash_loop",
    "error_burst",
    "latency_regression",
    "memory_leak",
    "queue_lag",
)
# IDs, split, ts and the group fingerprint f_01 to f_06 are left out on purpose.
FIELDS = ("service", "summary") + tuple(f"x_{i:02d}" for i in range(1, 11))


def template(name: str, prompt_dir=PROMPT_DIR) -> str:
    return (Path(prompt_dir) / f"{name}.txt").read_bytes().decode("utf-8")


def task_json(task: dict) -> str:
    parts = []
    for field in FIELDS:
        value = task[field]
        text = f"{value:.6f}" if field.startswith("x_") else json.dumps(value)
        parts.append(f'"{field}": {text}')
    return "{" + ", ".join(parts) + "}"


def tool_config(tool: dict) -> dict:
    argument = tool["argument"]
    schema = {
        "type": "object",
        "properties": {argument: {"type": "string", "enum": list(CLASSES)}},
        "required": [argument],
    }
    spec = {"name": tool["name"], "description": "Reports the fault class of the incident.",
            "inputSchema": {"json": schema}}
    return {"tools": [{"toolSpec": spec}], "toolChoice": {"tool": {"name": tool["name"]}}}


def request(name: str, task: dict, plan: dict, prompt_dir=PROMPT_DIR) -> dict:
    """Keyword arguments of one Converse call."""
    model = plan["nova_lite"]
    text = template(name, prompt_dir).replace("{{TASK}}", task_json(task))
    return {
        "modelId": model["model_id"],
        "messages": [{"role": "user", "content": [{"text": text}]}],
        "inferenceConfig": dict(model["inference"]),
        "toolConfig": tool_config(model["tool"]),
    }


def config_hash(name: str, plan: dict, prompt_dir=PROMPT_DIR) -> str:
    """Hash of what decides an answer: model, inference, tool, fields and the prompt."""
    model = plan["nova_lite"]
    config = {
        "model": model["model_id"],
        "inference": model["inference"],
        "tool": tool_config(model["tool"]),
        "fields": FIELDS,
        "prompt": hashlib.sha256(template(name, prompt_dir).encode("utf-8")).hexdigest(),
    }
    return hashlib.sha256(json.dumps(config, sort_keys=True).encode()).hexdigest()


def parse_answer(response: dict, tool: dict) -> str | None:
    """The class name, or None for anything but one call of the tool with one known class."""
    content = response.get("output", {}).get("message", {}).get("content", [])
    calls = [block["toolUse"] for block in content if "toolUse" in block]
    if len(calls) != 1 or calls[0].get("name") != tool["name"]:
        return None
    arguments = calls[0].get("input")
    if not isinstance(arguments, dict) or set(arguments) != {tool["argument"]}:
        return None
    name = arguments[tool["argument"]]
    return name if isinstance(name, str) and name in CLASSES else None
