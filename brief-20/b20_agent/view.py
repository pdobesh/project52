"""The only place that builds text for the model. Everything that comes from the data or from a program is
untrusted: control characters are removed, it is cut, and it travels only under `untrusted_output`.
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

from . import tools

PROMPT_DIR = Path(__file__).resolve().parent / "prompt"
# Control, zero-width and direction characters. Tab and line feed stay.
_CONTROL = re.compile("[\x00-\x08\x0b-\x1f\x7f-\x9f\u200b-\u200f\u2028-\u202e\u2066-\u2069\ufeff]")


# Shapes of AWS credentials in untrusted text. The sandbox and the analyst already remove their own keys; this
# also covers a bare secret access key (40 base64 characters with both cases; a real key can have no digit) that a
# program printed. An encoded or split key passes.
_CREDENTIALS = (
    re.compile(r"(?:AKIA|ASIA)[A-Z0-9]{16}"),
    re.compile(r"(?:IQoJ|FwoG|FQoG)[A-Za-z0-9/+=]{80,}"),  # session token
    re.compile(r"(?<![A-Za-z0-9/+])(?=[A-Za-z0-9/+]{0,39}[A-Z])(?=[A-Za-z0-9/+]{0,39}[a-z])"
               r"[A-Za-z0-9/+]{40}(?![A-Za-z0-9/+])"),  # secret access key
)


def redact(text) -> str:
    """Cleaned text without credential shapes. Call it before cutting, so no part of a key survives a cut."""
    text = clean(text)
    for pattern in _CREDENTIALS:
        text = pattern.sub("<REDACTED>", text)
    return text


def system_prompt() -> str:
    return (PROMPT_DIR / "system.txt").read_text("utf-8")


def templates() -> dict:
    return json.loads((PROMPT_DIR / "tool-results.json").read_text("utf-8"))


def canonical_json(value) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode()


def prompt_sha256() -> str:
    """Hash of everything constant that the model sees; the question is not part of it."""
    parts = {
        "system": system_prompt(),
        "user": (PROMPT_DIR / "user.txt").read_text("utf-8"),
        "tool_results": templates(),
        "tools": tools.schemas(),
        "descriptions": tools.DESCRIPTIONS,
    }
    return hashlib.sha256(canonical_json(parts)).hexdigest()


def clean(text) -> str:
    return _CONTROL.sub("", str(text))


def cut(text, limit: int) -> str:
    text = clean(text)
    return text if len(text) <= limit else text[: max(limit - 6, 0)] + " [cut]"


def head_tail(text, head: int, tail: int) -> str:
    text = clean(text)
    return text if len(text) <= head + tail else f"{text[:head]}\n[cut]\n{text[-tail:]}"


def user_message(task: dict) -> str:
    """Question, dictionary and answer_spec only: no task ID, table set, path or hash of the task row."""
    return (PROMPT_DIR / "user.txt").read_text("utf-8").format(
        question=clean(task["question"]),
        dictionary=clean(json.dumps(task["dictionary"], ensure_ascii=False)),
        answer_spec=clean(json.dumps(task["answer_spec"], ensure_ascii=False)),
    )


def _clean_value(value):
    if isinstance(value, str):
        return redact(value)
    if isinstance(value, dict):
        return {redact(key): _clean_value(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_clean_value(item) for item in value]
    return value


def run_result(run_no: int, execution: dict, chars: dict) -> dict:
    """What the model sees of one run."""
    status = execution.get("exit_status")
    untrusted = {}
    if status == "ok":
        result = _clean_value(execution.get("result_vars") or {})
        text = json.dumps(result, ensure_ascii=False)
        untrusted["result_vars"] = result if len(text) <= chars["result_vars"] else cut(text, chars["result_vars"])
        if execution.get("stdout"):
            untrusted["stdout"] = head_tail(redact(execution["stdout"]), chars["stdout_head"], chars["stdout_tail"])
    else:
        # The end of stdout and stderr holds the type, message and line of the error.
        error = redact(execution.get("stdout") or "")[-(chars["program_error"] - 200):]
        detail = cut(redact(execution.get("exit_detail") or ""), 190)
        untrusted["error"] = cut(f"{detail}\n{error}".strip(), chars["program_error"])
    return {"run_no": run_no, "exit_status": status, "untrusted_output": untrusted}


def findings(items: list, chars: dict) -> list[dict]:
    """Findings of the layer: fixed templates with column names, at most five."""
    shown, used = [], 0
    for item in items[: chars["findings_count"]]:
        entry = {
            "check": cut(item.get("check", ""), 40),
            "code": cut(item.get("code", ""), 20),
            "message": cut(item.get("message", ""), 300),
        }
        used += sum(map(len, entry.values()))
        if used > chars["findings"]:
            break
        shown.append(entry)
    return shown
