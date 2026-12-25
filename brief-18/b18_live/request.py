"""Prompt, request, parser of the answer, and the hashes of all of it.

    python -m b18_live.request      prints the values that analysis-plan-v1.yaml must carry

This module sees task lines and nothing else: it never opens a label file or dgp.yaml.
"""

import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CONFIG_PATH = ROOT / "evals" / "llm-config-v1.json"
PROMPT_PATH = ROOT / "evals" / "prompt-v1.txt"
ABSTAIN = "abstain"
PARSER = "forced-tool-enum/1"

# Alphabetical, so that the list does not repeat the published order by frequency.
CLASSES = (
    "cpu_saturation",
    "crash_loop",
    "error_burst",
    "latency_regression",
    "memory_leak",
    "queue_lag",
)
# Left out on purpose: IDs, split, variant and time are bookkeeping, f_01 to f_06 a fingerprint of
# the group without class signal.
FIELDS = ("service", "summary") + tuple(f"x_{i:02d}" for i in range(1, 11))

TOOL = {
    "name": "report_fault",
    "description": "Reports the fault class of the incident.",
    "inputSchema": {
        "json": {
            "type": "object",
            "properties": {"fault_class": {"type": "string", "enum": list(CLASSES)}},
            "required": ["fault_class"],
        }
    },
}


def load_config(path=CONFIG_PATH) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def template() -> str:
    return PROMPT_PATH.read_bytes().decode("utf-8")


def prompt_sha256() -> str:
    return hashlib.sha256(PROMPT_PATH.read_bytes()).hexdigest()


def config_hash(config: dict) -> str:
    """Hash of what decides an answer. The remark `awaiting_owner` and the suites do not count."""
    decisive = {
        "request": config["request"],
        "prompt_sha256": prompt_sha256(),
        "fields": FIELDS,
        "tool": TOOL,
        "parser": PARSER,
    }
    text = json.dumps(decisive, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def task_json(task: dict) -> str:
    parts = []
    for name in FIELDS:
        value = task[name]
        parts.append(f'"{name}": ' + (f"{value:.6f}" if name.startswith("x_") else json.dumps(value)))
    return "{" + ", ".join(parts) + "}"


def build(task: dict, config: dict) -> dict:
    """Keyword arguments of one Converse call."""
    text = template().replace("{{TASK}}", task_json(task))
    return {
        "modelId": config["request"]["model_id"],
        "messages": [{"role": "user", "content": [{"text": text}]}],
        "inferenceConfig": dict(config["request"]["inference"]),
        "toolConfig": {
            "tools": [{"toolSpec": TOOL}],
            "toolChoice": {"tool": {"name": TOOL["name"]}},
        },
    }


def parse(response: dict) -> str:
    """The class named by the forced tool, or `abstain` for every answer that cannot be read."""
    if response.get("stopReason") not in ("tool_use", "end_turn"):
        return ABSTAIN  # cut off at maxTokens, filtered, blocked
    message = (response.get("output") or {}).get("message") or {}
    uses = [block["toolUse"] for block in message.get("content") or [] if "toolUse" in block]
    named = set()
    for use in uses:
        value = use.get("input")
        if use.get("name") != TOOL["name"] or not isinstance(value, dict) or set(value) != {"fault_class"}:
            return ABSTAIN
        name = value["fault_class"]
        if not isinstance(name, str) or name not in CLASSES:
            return ABSTAIN
        named.add(name)
    return named.pop() if len(named) == 1 else ABSTAIN


def main() -> int:
    config = load_config()
    print(f"prompt_sha256: {prompt_sha256()}")
    print(f"config_hash: {config_hash(config)}")
    for name in config["awaiting_owner"]:
        print(f"waits for the owner: {name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
