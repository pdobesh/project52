"""State machine of one attempt: at most six model calls.

| call | state            | offered            |
|------|------------------|--------------------|
| 1, 2 | DECLARE          | declare_analysis   |
| 2, 3 | WORK             | run_code, submit   |
| 4    | WORK             | submit             |
| s+1  | REPAIR           | run_code, submit   |
| s+2  | REPAIR           | submit             |

`s` is the call of the first accepted submission, when the verification layer blocked it. A submission is
accepted when its program ended `ok`. The code here and the checks of the tool input decide what is done;
a tool that is not offered is refused and the call is spent.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field

from . import tools, view

DECLARE_STATE, WORK_STATE, REPAIR_STATE, DONE_STATE = "DECLARE", "WORK", "REPAIR", "DONE"
_NUMBER = re.compile(r"(?<![A-Za-z_\d.])-?\d+(?:\.\d+)?")


@dataclass
class Env:
    """What one attempt needs. None of it knows a label.

    call(**request)                   Converse through the queue
    analyst                           b20_agent.analyst.Analyst
    declaration_problems(contract, dictionary) -> [{path, code, allowed}]
    canonical_bytes(contract) -> bytes
    result_sha256(result_vars) -> str
    data_profile(task, contract) -> dict
    verify(submission, launcher, mode) -> {verdict, findings, n_runs, replay_ok}
    """

    call: object
    analyst: object
    declaration_problems: object
    canonical_bytes: object
    result_sha256: object
    data_profile: object
    verify: object
    config: dict
    model_id: str


@dataclass
class Submission:
    code: str
    code_sha256: str
    execution: dict
    delivered: dict
    summary_mismatch: bool
    verdict: str = ""
    findings: list = field(default_factory=list)
    n_runs: int = 0
    replay_ok: object = None
    input_tokens: int = 0  # up to and including this submission
    output_tokens: int = 0
    latency_ms: float = 0.0  # model calls and runs up to this submission, without the layer


@dataclass
class Record:
    calls: list = field(default_factory=list)
    contract: dict | None = None
    contract_sha256: str | None = None
    first: Submission | None = None
    second: Submission | None = None
    exec_ids: list = field(default_factory=list)
    code_sha256s: list = field(default_factory=list)
    ok_runs: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    latency_ms: float = 0.0


def table_set_id(task: dict) -> str:
    """The folder of the tables: data/<table_set_id>/<name>.csv."""
    found = {table["path"].replace("\\", "/").split("/")[-2] for table in task["tables"]}
    if len(found) != 1:
        raise ValueError("the tables of a question are not in one table set")
    return found.pop()


class _Launcher:
    """Runs the submitted program again for the verification layer. It names neither question nor table set."""

    backend = "lambda"

    def __init__(self, attempt: "_Attempt", submission: Submission):
        self.attempt, self.submission = attempt, submission

    def run(self, relation: str, relation_index: int = 0) -> dict:
        original = self.submission.execution
        replay_of = None
        if relation == "replay":
            replay_of = {
                "exec_id": original.get("exec_id"),
                "result_vars_sha256": self.attempt.env.result_sha256(original.get("result_vars")),
            }
        execution = self.attempt.execute(self.submission.code, relation, relation_index, replay_of)
        names = ("exit_status", "result_vars", "run_log", "relation_info")
        return {name: execution.get(name) for name in names}


class _Attempt:
    def __init__(self, task: dict, env: Env):
        self.task, self.env = task, env
        self.chars = env.config["chars"]
        self.text = view.templates()
        self.record = Record()
        self.state = DECLARE_STATE
        self.number = 0  # number of the current model call, from 1
        self.repair_from = 0
        self.runs: list[tuple[str, dict]] = []
        self.model_ms = 0.0
        self.run_seconds_at_start = env.analyst.seconds

    # Offer

    def offered(self, number: int) -> list[str]:
        if number > self.env.config["max_calls"] or self.state == DONE_STATE:
            return []
        if self.state == DECLARE_STATE:
            return [tools.DECLARE] if number <= 2 else []
        if self.state == WORK_STATE:
            return [tools.RUN, tools.SUBMIT] if number <= 3 else [tools.SUBMIT] if number == 4 else []
        if number == self.repair_from:
            return [tools.RUN, tools.SUBMIT]
        return [tools.SUBMIT] if number == self.repair_from + 1 else []

    # Conversation

    def run(self) -> Record:
        config = self.env.config
        system = [{"text": view.system_prompt()}]
        inference = {"maxTokens": config["max_tokens"], "temperature": config["temperature"],
                     "topP": config["top_p"]}
        messages = [{"role": "user", "content": [{"text": view.user_message(self.task)}]}]
        while True:
            offered = self.offered(self.number + 1)
            if not offered:
                break
            self.number += 1
            response = self.env.call(
                messages=list(messages),
                system=system,
                inferenceConfig=inference,
                toolConfig=tools.tool_config(offered, config["tool_choice"]),
            )
            messages += self.turn(response, offered)
        self.record.latency_ms = self.latency()
        return self.record

    def turn(self, response: dict, offered: list[str]) -> list[dict]:
        """Handle one response; returns the assistant message and the answer to it."""
        usage = response.get("usage") or {}
        self.record.input_tokens += int(usage.get("inputTokens", 0))
        self.record.output_tokens += int(usage.get("outputTokens", 0))
        self.model_ms += float((response.get("metrics") or {}).get("latencyMs", 0))
        stop_reason = response.get("stopReason")
        content = list(((response.get("output") or {}).get("message") or {}).get("content") or [])
        uses = [block["toolUse"] for block in content if "toolUse" in block]
        log = {"state": self.state, "offered": offered, "tool": None, "stop_reason": stop_reason, "errors": []}
        self.record.calls.append(log)

        for index, block in enumerate(content):
            if "toolUse" in block and not isinstance(block["toolUse"].get("input"), dict):
                content[index] = {"toolUse": {**block["toolUse"], "input": {}}}
        assistant = {"role": "assistant", "content": content or [{"text": "(no content)"}]}

        if not uses:
            log["errors"].append("no_tool")
            following = self.offered(self.number + 1)
            if not following:
                return []
            text = self.text["no_tool"].format(tools=", ".join(following))
            return [assistant, {"role": "user", "content": [{"text": text}]}]

        first = uses[0]
        name = first.get("name")
        log["tool"] = name if name in tools.DESCRIPTIONS else "unknown"
        if name not in offered:
            ok, payload = self.failed(log, "not_offered")
        elif stop_reason == "max_tokens":
            ok, payload = self.failed(log, "invalid_input", [{"path": "$", "code": "wrong_type",
                                                             "allowed": "a complete input"}])
        elif name == tools.DECLARE:
            ok, payload = self.declare(first.get("input"), log)
        elif name == tools.RUN:
            ok, payload = self.run_code(first.get("input"), log)
        else:
            ok, payload = self.submit(first.get("input"), log)

        following = self.offered(self.number + 1)
        if not following:
            return []
        payload = {**payload, "calls_left": self.env.config["max_calls"] - self.number, "next_tools": following}
        results = [self.tool_result(first, ok, payload)]
        for extra in uses[1:]:
            log["errors"].append("ignored_tool")
            results.append(self.tool_result(extra, False, {"message": self.text["ignored"]}))
        return [assistant, {"role": "user", "content": results}]

    @staticmethod
    def tool_result(use: dict, ok: bool, payload: dict) -> dict:
        return {"toolResult": {"toolUseId": use.get("toolUseId"), "content": [{"json": payload}],
                               "status": "success" if ok else "error"}}

    def failed(self, log: dict, code: str, problems: list | None = None) -> tuple[bool, dict]:
        log["errors"].append(code)
        payload = {"message": self.text[code]}
        if problems:
            log["errors"] += [problem["code"] for problem in problems]
            payload["problems"] = problems
        return False, payload

    # Tools

    def declare(self, value, log) -> tuple[bool, dict]:
        if not isinstance(value, dict) or "seeds" in value:
            return self.failed(log, "invalid_input", [{"path": "$", "code": "unknown_field" if isinstance(
                value, dict) else "wrong_type", "allowed": "the fields of the schema"}])
        if len(json.dumps(value)) > self.chars["declaration"]:
            return self.failed(log, "invalid_input", [{"path": "$", "code": "out_of_range",
                                                      "allowed": f"at most {self.chars['declaration']} characters"}])
        contract = {**value, "seeds": list(self.env.config["seeds"])}
        problems = self.env.declaration_problems(contract, self.task["dictionary"])
        if problems:
            # Only path, rule and what the schema allows; never a value of the model or a correction.
            shown = [{key: view.cut(problem.get(key, ""), 200) for key in ("path", "code", "allowed")}
                     for problem in problems[:3]]
            return self.failed(log, "invalid_input", shown)
        body = self.env.canonical_bytes(contract)
        self.record.contract = json.loads(body)
        self.record.contract_sha256 = hashlib.sha256(body).hexdigest()
        self.state = WORK_STATE
        return True, {"message": self.text["accepted"]}

    def execute(self, code: str, relation: str = "none", relation_index: int = 0, replay_of=None) -> dict:
        execution = self.env.analyst.run(
            question_id=self.task["task_id"],
            table_set_id=table_set_id(self.task),
            code=code,
            contract=self.record.contract,
            contract_sha256=self.record.contract_sha256,
            relation=relation,
            relation_index=relation_index,
            replay_of=replay_of,
        )
        if execution.get("exec_id"):
            self.record.exec_ids.append(execution["exec_id"])
        return execution

    def new_run(self, code: str) -> tuple[int, str, dict]:
        code = code.replace("\r\n", "\n").replace("\r", "\n")  # the analyst refuses a carriage return
        execution = self.execute(code)
        self.runs.append((code, execution))
        self.record.code_sha256s.append(hashlib.sha256(code.encode()).hexdigest())
        if execution["exit_status"] == "ok":
            self.record.ok_runs += 1
        return len(self.runs), code, execution

    def run_code(self, value, log) -> tuple[bool, dict]:
        problems = tools.check_input(tools.RUN, value, self.chars)
        if problems:
            return self.failed(log, "invalid_input", problems)
        number, _, execution = self.new_run(value["code"])
        return execution["exit_status"] == "ok", view.run_result(number, execution, self.chars)

    def submit(self, value, log) -> tuple[bool, dict]:
        problems = tools.check_input(tools.SUBMIT, value, self.chars)
        if problems:
            return self.failed(log, "invalid_input", problems)
        if "run_no" in value:
            number = value["run_no"]
            if not 1 <= number <= len(self.runs) or self.runs[number - 1][1]["exit_status"] != "ok":
                return self.failed(log, "bad_run_no")
            code, execution = self.runs[number - 1]
        else:
            number, code, execution = self.new_run(value["code"])
            if execution["exit_status"] != "ok":
                log["errors"].append("submit_failed")
                return False, {"message": self.text["submit_failed"],
                               **view.run_result(number, execution, self.chars)}
        return self.accept(code, execution, value.get("summary", ""), log)

    # Submission and layer

    def latency(self) -> float:
        return round(self.model_ms + 1000 * (self.env.analyst.seconds - self.run_seconds_at_start), 1)

    def delivered(self, execution: dict, summary: str) -> tuple[dict, bool]:
        """What goes out, and whether a number of the summary is neither executed nor declared."""
        spec, result = self.task["answer_spec"], execution.get("result_vars") or {}
        decimals = spec.get("decimals", 6)
        declared = {float(x) for x in _NUMBER.findall(json.dumps(self.record.contract))}
        other = [float(x) for x in _NUMBER.findall(summary)]
        other = [x for x in other if x not in declared]
        executed = {round(float(v), decimals) for v in result.values()
                    if isinstance(v, (int, float)) and not isinstance(v, bool)}
        out = {"answer": result.get("answer"),
               "finding": result.get("finding") if spec.get("needs_finding") else None,
               "other_numbers": other}
        return out, any(round(x, decimals) not in executed for x in other)

    def accept(self, code: str, execution: dict, summary: str, log) -> tuple[bool, dict]:
        delivered, mismatch = self.delivered(execution, summary)
        submission = Submission(
            code=code,
            code_sha256=hashlib.sha256(code.encode()).hexdigest(),
            execution=execution,
            delivered=delivered,
            summary_mismatch=mismatch,
            input_tokens=self.record.input_tokens,
            output_tokens=self.record.output_tokens,
            latency_ms=self.latency(),
        )
        earlier = self.record.first
        if earlier is None:
            self.record.first = submission
        else:
            self.record.second = submission
        if earlier is not None and (earlier.execution is execution and earlier.delivered == delivered):
            # The very same run again: the layer would say the same.
            submission.verdict, submission.findings = earlier.verdict, earlier.findings
        else:
            self.check(submission, "full" if earlier is None else "stop_early")
        if submission.verdict == "pass" or earlier is not None:
            self.state = DONE_STATE
            return True, {}
        self.state = REPAIR_STATE
        self.repair_from = self.number + 1
        log["errors"].append("blocked")
        return False, {"message": self.text["blocked"], "findings": view.findings(submission.findings, self.chars)}

    def check(self, submission: Submission, mode: str) -> None:
        execution = submission.execution
        result = self.env.verify(
            {
                "code": submission.code,
                "contract": self.record.contract,
                "dictionary": self.task["dictionary"],
                "answer_spec": self.task["answer_spec"],
                "delivered": submission.delivered,
                "result_vars": execution.get("result_vars"),
                "run_log": execution.get("run_log"),
                "exit_status": execution.get("exit_status"),
                "code_sha256": submission.code_sha256,
                "contract_sha256": self.record.contract_sha256,
                "data_profile": self.env.data_profile(self.task, self.record.contract),
                "model_id": self.env.model_id,
            },
            _Launcher(self, submission),
            mode,
        )
        if result.get("verdict") not in ("pass", "block"):
            raise ValueError("the layer returned no verdict")
        submission.verdict = result["verdict"]
        submission.findings = list(result.get("findings") or [])
        submission.n_runs = result.get("n_runs", 0)
        submission.replay_ok = result.get("replay_ok")


def run_attempt(task: dict, env: Env) -> Record:
    """One conversation about one question. Failures of the tool and of the model call pass through."""
    return _Attempt(task, env).run()


__all__ = ["Env", "Record", "Submission", "run_attempt", "table_set_id"]
