"""Stand-ins for the model, the analyst and the layer. No program of a recording is ever executed."""

from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path

from b20_agent import loop
from b20_agent.analyst import Analyst
from b20_exec import canon, contract

BRIEF = Path(__file__).resolve().parents[2]
RECORDED = json.loads((Path(__file__).parent / "recordings" / "converse-v1.json").read_text("utf-8"))
PROGRAMS = RECORDED["programs"]
CONFIG = json.loads((BRIEF / "b20_agent" / "config-v1.json").read_text("utf-8"))

QUESTION_ID = "0123456789abcdef"
SET_ID = "fedcba9876543210"
FAMILY = "simpson_reversal"
PACKAGE = "a" * 64


def task(question_id: str = QUESTION_ID, set_id: str = SET_ID) -> dict:
    return {
        "task_id": question_id,
        "question": "What is the mean score of the visits?",
        "tables": [{"name": "visits", "path": f"data/{set_id}/visits.csv", "rows": 3, "sha256": "0" * 64}],
        "dictionary": {"tables": [{"name": "visits", "columns": [
            {"name": "visit_id"}, {"name": "plan"}, {"name": "score"}]}]},
        "answer_spec": {"unit": "points", "decimals": 1, "needs_finding": False},
    }


def label(question_id: str = QUESTION_ID, family: str = FAMILY) -> dict:
    return {"task_id": question_id, "family": family, "reference_value": 5.0, "band_low": 4.9, "band_high": 5.1,
            "mistake_name": "recorded", "mistake_value": 7.0, "mistake_low": 6.9, "mistake_high": 7.1,
            "expected_finding": None}


def response(*uses, text=None, stop="tool_use", usage=None) -> dict:
    """`uses` are (tool name, input) pairs."""
    out = copy.deepcopy(RECORDED["response"])
    content = out["output"]["message"]["content"]
    if text is not None:
        content.append({"text": text})
    for index, (name, value) in enumerate(uses):
        content.append({"toolUse": {"toolUseId": f"use-{index}", "name": name, "input": copy.deepcopy(value)}})
    out["stopReason"] = stop
    if usage:
        out["usage"] = usage
    return out


def declare(**changes):
    return response(("declare_analysis", {**RECORDED["declaration"], **changes}))


def run_code(name="good"):
    return response(("run_code", {"code": PROGRAMS[name]}))


def submit(run_no=None, program=None, summary=None):
    value = {}
    if run_no is not None:
        value["run_no"] = run_no
    if program is not None:
        value["code"] = PROGRAMS[program]
    if summary is not None:
        value["summary"] = summary
    return response(("submit_answer", value))


class Model:
    """Answers the calls in the order of the script and keeps what was sent."""

    def __init__(self, *script):
        self.script, self.requests = list(script), []

    def __call__(self, **request):
        self.requests.append(copy.deepcopy(request))
        return self.script.pop(0)

    def offered(self):
        return [[t["toolSpec"]["name"] for t in r["toolConfig"]["tools"]] for r in self.requests]

    def results(self, call: int) -> list[dict]:
        """The tool results that the request of call `call` (from 1) ends with."""
        return [b["toolResult"] for b in self.requests[call - 1]["messages"][-1]["content"] if "toolResult" in b]


class Executor:
    """Stands for `rl-ds-analyst`: a prepared response per recorded program."""

    def __init__(self, stdout="recorded output", value=5.0):
        self.requests, self.stdout, self.value, self.broken = [], stdout, value, []

    def __call__(self, request):
        self.requests.append(copy.deepcopy(request))
        if self.broken:
            failure = self.broken.pop(0)
            if failure is not None:
                if isinstance(failure, Exception):
                    raise failure
                return failure
        code = request["code"]
        status = "error" if code == PROGRAMS["crash"] else "timeout" if code == PROGRAMS["slow"] else "ok"
        result = {"answer": self.value, "n_used": 3} if status == "ok" else None
        log = {"schema": canon.RUN_LOG_SCHEMA, "truncated": False, "imports_outside_list": [], "environment": {},
               "tables_read": [{"name": "visits", "rows": 3, "columns": 3, "calls": 1}], "drops": [],
               "joins": [], "tests": [], "fits": [], "corrections": [], "looks": [],
               "totals": {"tests": 0, "pvalues": 0, "fits": 0, "looks": 0, "rows_dropped": 0}}
        return {
            "exec_id": f"{len(self.requests):016x}", "exit_status": status, "result_vars": result,
            "run_log": log, "stdout": self.stdout, "exit_detail": None if status == "ok" else status,
            "code_sha256": hashlib.sha256(code.encode()).hexdigest(),
            "contract_sha256": request["contract_sha256"], "manifest": {"package_sha256": PACKAGE},
            "refusal_code": None, "infra_error": None,
        }


class Layer:
    """Verdicts in order; `pass` when the list is used up."""

    def __init__(self, *verdicts, message="Column visits.plan is used but not declared."):
        self.verdicts, self.seen, self.message = list(verdicts), [], message

    def __call__(self, submission, launcher, mode):
        self.seen.append((copy.deepcopy(submission), mode))
        verdict = self.verdicts.pop(0) if self.verdicts else "pass"
        found = [] if verdict == "pass" else [{"check": "CON", "code": "CON-02", "message": self.message}]
        return {"verdict": verdict, "findings": found, "n_runs": 0, "replay_ok": True}


def analyst(executor) -> Analyst:
    return Analyst(executor, run_id="b20-20270113T220000Z-5e6f7a8b", executor_contract_sha256="b" * 64,
                   limits=CONFIG["limits"], seeds=CONFIG["seeds"], model_id=CONFIG["model_id"],
                   prompt_sha256="c" * 64, sandbox_package_sha256=PACKAGE, sleep=lambda _s: None,
                   timer=lambda: 0.0)


def environment(model, executor=None, layer=None) -> loop.Env:
    return loop.Env(
        call=model, analyst=analyst(executor or Executor()), declaration_problems=contract.validate,
        canonical_bytes=contract.canonical_bytes, result_sha256=canon.result_vars_sha256,
        data_profile=lambda _task, _contract: {"sentinels": {}, "max_rows_per_cluster": {}, "censored_rows": {}},
        verify=layer or Layer(), config=CONFIG, model_id=CONFIG["model_id"])


def attempt(*script, executor=None, layer=None):
    model = Model(*script)
    env = environment(model, executor, layer)
    return loop.run_attempt(task(), env), model, env
