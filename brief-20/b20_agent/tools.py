"""The three tools: their schemas, what a state offers and the check of the input in code.

The content of a declaration is checked by the contract checker that the caller passes in (step 10);
this module checks only what belongs to the loop.
"""

from __future__ import annotations

import json
from pathlib import Path

HERE = Path(__file__).resolve().parent

DECLARE, RUN, SUBMIT = "declare_analysis", "run_code", "submit_answer"

DESCRIPTIONS = {
    DECLARE: "Declare how the question will be analysed. Accepted once; it cannot be changed.",
    RUN: "Run one program in the sandbox and see its result.",
    SUBMIT: "Submit the answer: a successful earlier run (run_no) or a new program (code).",
}


def schema(name: str) -> dict:
    return json.loads((HERE / "tool_schemas" / f"{name}.schema.json").read_text("utf-8"))


def schemas() -> dict[str, dict]:
    return {name: schema(name) for name in (DECLARE, RUN, SUBMIT)}


def tool_config(offered: list[str], choice: str) -> dict:
    """Converse toolConfig. `choice` is `forced` (one tool: that tool, more: any) or `auto`."""
    specs = [
        {"toolSpec": {"name": name, "description": DESCRIPTIONS[name], "inputSchema": {"json": schema(name)}}}
        for name in offered
    ]
    if choice == "auto":
        picked = {"auto": {}}
    elif len(offered) == 1:
        picked = {"tool": {"name": offered[0]}}
    else:
        picked = {"any": {}}
    return {"tools": specs, "toolChoice": picked}


def _problem(path: str, code: str, allowed: str) -> dict:
    return {"path": path, "code": code, "allowed": allowed}


def check_input(name: str, value, chars: dict) -> list[dict]:
    """Problems of a run_code or submit_answer input; an empty list means valid. Nothing is repaired."""
    if not isinstance(value, dict):
        return [_problem("$", "wrong_type", "object")]
    fields = {RUN: ("code",), SUBMIT: ("run_no", "code", "summary")}[name]
    found = [_problem("$", "unknown_field", ", ".join(fields)) for key in value if key not in fields][:1]
    if "code" in value or name == RUN:
        code = value.get("code")
        if not isinstance(code, str) or not code.strip():
            found.append(_problem("code", "missing_field" if code is None else "wrong_type", "non-empty string"))
        elif any("\ud800" <= char <= "\udfff" for char in code):
            found.append(_problem("code", "not_allowed", "valid UTF-8"))
        elif len(code) > chars["code"]:
            found.append(_problem("code", "out_of_range", f"at most {chars['code']} characters"))
    if name == SUBMIT:
        if ("run_no" in value) == ("code" in value):
            found.append(_problem("$", "not_allowed", "exactly one of run_no and code"))
        number = value.get("run_no")
        if "run_no" in value and (isinstance(number, bool) or not isinstance(number, int)):
            found.append(_problem("run_no", "wrong_type", "integer"))
        summary = value.get("summary", "")
        if not isinstance(summary, str):
            found.append(_problem("summary", "wrong_type", "string"))
        elif len(summary) > chars["summary"]:
            found.append(_problem("summary", "out_of_range", f"at most {chars['summary']} characters"))
    return found[:3]
