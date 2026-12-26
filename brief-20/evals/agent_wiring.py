"""Connects the agent loop to the contract of step 10, the layer of step 11 and the graders of step 7.

The only code of the live run that sees labels. `b20_agent` imports none of this.
"""

from __future__ import annotations

from dataclasses import asdict, is_dataclass
from pathlib import Path

from b20_agent import loop, rows
from b20_agent.analyst import AnalystUnavailable
from b20_exec import canon, contract
from b20_grade import grade as grading
from b20_verify import InfraError as VerifyInfraError
from b20_verify import verify
from b20_verify.profile import data_profile

# Failures of the tool: the attempt is discarded and repeated, never turned into an outcome.
TOOL_FAILURES = (AnalystUnavailable, VerifyInfraError, grading.InfraError)


def declaration_problems(declared: dict, dictionary: dict) -> list[dict]:
    return contract.validate(declared, dictionary)


def _verify(submission: dict, launcher, mode: str) -> dict:
    """An exception inside the layer is not a failure of the tool: the answer does not leave (plan, missing:
    layer_exception). Sampling the attempt again would give the model a second chance."""
    try:
        result = verify(submission, launcher, mode)
    except TOOL_FAILURES:
        raise
    except Exception as error:  # noqa: BLE001 - reported as a finding, never as a pass
        return {"verdict": "block", "n_runs": 0, "replay_ok": None, "findings": [
            {"check": "layer", "code": "LAYER-ERR", "message": f"The check failed: {type(error).__name__}."}]}
    return asdict(result) if is_dataclass(result) else dict(result)


def profile_reader(taskset: Path):
    """Counts from the public tables of a question, as the caller of the layer computes them."""
    def profile(task: dict, _contract: dict) -> dict:
        tables = {t["name"]: (Path(taskset) / t["path"]).read_bytes().decode("utf-8") for t in task["tables"]}
        return data_profile(tables, task["dictionary"])
    return profile


def environment(*, call, analyst, config: dict, taskset: Path) -> loop.Env:
    return loop.Env(
        call=call,
        analyst=analyst,
        declaration_problems=declaration_problems,
        canonical_bytes=contract.canonical_bytes,
        result_sha256=canon.result_vars_sha256,
        data_profile=profile_reader(taskset),
        verify=_verify,
        config=config,
        model_id=config["model_id"],
    )


class FreshRunner:
    """A submitted program on another table set of its question, with the frozen declaration of the attempt."""

    backend = "lambda"

    def __init__(self, analyst, record):
        self.analyst, self.record = analyst, record

    def __call__(self, code: str, question_id: str, table_set_id: str) -> dict:
        execution = self.analyst.run(question_id=question_id, table_set_id=table_set_id, code=code,
                                     contract=self.record.contract,
                                     contract_sha256=self.record.contract_sha256)
        if execution.get("exec_id"):
            self.record.exec_ids.append(execution["exec_id"])
        return execution


def result_rows(task: dict, label: dict, record, analyst, fresh_labels, model_id: str):
    """Rows of both arms and the side record. Runs after the conversation has ended.

    Without fresh table sets (the smoke run on development questions) a question of a rate family is
    graded on its one table and marked `fresh_not_run`.
    """
    fresh_not_run = fresh_labels is None and label.get("family") in grading.RATE_FAMILIES
    own_table = {**label, "family": None}
    cache: dict = {}

    def grade_with(row, submission, fresh, store):
        return grading.grade(
            task, row,
            {"question_id": task["task_id"], "code": submission.code,
             "code_sha256": submission.code_sha256, "model_id": model_id},
            submission.execution,
            fresh_runner=fresh, fresh_labels=fresh_labels, cache=store)

    def graded(submission):
        fresh = FreshRunner(analyst, record) if fresh_labels is not None else None
        return grade_with(own_table if fresh_not_run else label, submission, fresh, cache)

    def table_only(submission):
        return grade_with(own_table, submission, None, None)

    built, detail = rows.build(record, graded, table_only)
    detail["fresh_not_run"] = fresh_not_run
    detail["exec_ids"] = list(record.exec_ids)
    return built, detail
