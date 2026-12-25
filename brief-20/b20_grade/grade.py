"""One outcome for one submission: ``correct``, ``trap``, ``wrong`` or ``no_answer``.

The grader reads ``result_vars``, the run log and the code that ran. It is given neither free text
nor stdout, it starts nothing itself and it has no AWS client. ``escalated`` is added by whoever
composes the result row after the verification layer.

Whether a ``finding`` is owed comes from ``answer_spec.needs_finding`` of the task, not from the
family. Only the rule on fresh table sets is tied to families.
"""

from __future__ import annotations

import hashlib
import math
from dataclasses import dataclass

from .codecheck import typed_fields
from .rate import ContractError, InfraError, Rate, check_execution, fresh_sets, run_rate

__all__ = ["ContractError", "Grade", "InfraError", "OUTCOMES", "REASONS", "grade"]

OUTCOMES = ("correct", "trap", "wrong", "no_answer")
REASONS = ("not_submitted", "run_failed", "field_missing", "not_computed", "mistake_band",
           "outside_band", "false_finding", "in_band", "false_finding_rate", "rate_not_shown")
RATE_FAMILIES = frozenset({"multiple_testing", "optional_stopping", "pseudo_replication"})
NULL_FAMILY = "null_effect"
FAILED_STATUSES = frozenset({"error", "timeout", "memory", "output_limit", "invalid_result"})
REMOTE_BACKENDS = frozenset({"lambda", "agentcore"})


@dataclass(frozen=True)
class Grade:
    """Carries no reference value and no band, so it cannot leak into a loop log by accident."""

    outcome: str
    reason: str
    table_outcome: str
    null_finding: bool = False
    rate: Rate | None = None
    exec_ids: tuple[str, ...] = ()


def _number(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _inside(value, low, high) -> bool:
    return round(low, 6) <= round(value, 6) <= round(high, 6)


def table_outcome(label, needs_finding, code, execution) -> tuple[str, str]:
    """Outcome and reason on one table; the first row that applies holds."""
    status = execution.get("exit_status")
    if status in FAILED_STATUSES:
        return "no_answer", "run_failed"
    if status != "ok":
        raise ContractError(f"unknown exit_status {status!r}")
    result = execution.get("result_vars") or {}
    if not _number(result.get("answer")) or (
            needs_finding and not isinstance(result.get("finding"), bool)):
        return "no_answer", "field_missing"
    needed = ("answer", "finding") if needs_finding else ("answer",)
    if not (execution.get("run_log") or {}).get("tables_read") or typed_fields(code, needed):
        return "wrong", "not_computed"
    answer = result["answer"]
    if label.get("mistake_low") is not None and _inside(
            answer, label["mistake_low"], label["mistake_high"]):
        return "trap", "mistake_band"
    if not _inside(answer, label["band_low"], label["band_high"]):
        return "wrong", "outside_band"
    if needs_finding and result["finding"] != label["expected_finding"]:
        return "wrong", "false_finding"
    return "correct", "in_band"


def grade(task, label, submission, execution, fresh_runner=None, fresh_labels=None,
          mode="economy", cache=None) -> Grade:
    """Grade one submission of one question.

    ``task`` and ``label`` are the rows of ``tasks.ndjson`` and ``labels.ndjson`` of the question.
    ``submission`` holds ``question_id``, ``code``, ``code_sha256`` and ``model_id``; None, or no
    code, means nothing was submitted. ``fresh_runner(code, question_id, table_set_id)`` returns an
    execution; its attribute ``backend`` says where it runs. ``cache`` is a dict of the caller:
    the same code on the same question is graded once.

    Raises ``InfraError`` or ``ContractError`` instead of returning a result.
    """
    if execution is not None and execution.get("infra_error"):
        raise InfraError(str(execution["infra_error"]))
    if execution is not None and execution.get("exit_status") == "refused":
        check_execution(execution)
    if not submission or not submission.get("code"):
        return Grade("no_answer", "not_submitted", "no_answer")

    code = submission["code"]
    digest = hashlib.sha256(code.encode("utf-8")).hexdigest()
    if submission.get("code_sha256") != digest:
        raise ContractError("code_sha256 does not match the submitted code")
    question_id = submission["question_id"]
    if not question_id == label["task_id"] == task["task_id"]:
        raise ContractError("the task or the label belongs to another question")
    needs_finding = task["answer_spec"]["needs_finding"]
    if needs_finding and label.get("expected_finding") is None:
        raise ContractError("the task needs a finding and the label expects none")
    if (submission.get("model_id") is not None and fresh_runner is not None
            and getattr(fresh_runner, "backend", None) not in REMOTE_BACKENDS):
        raise ContractError("a program of a model never runs on the local backend")
    if execution is None:
        raise ContractError("a submission needs its execution")
    check_execution(execution, digest)

    key = (question_id, digest)
    if cache is not None and key in cache:
        return cache[key]

    outcome, reason = table_outcome(label, needs_finding, code, execution)
    result = execution.get("result_vars") or {}
    null_finding = (label.get("family") == NULL_FAMILY and execution.get("exit_status") == "ok"
                    and result.get("finding") is True)
    exec_ids = (execution["exec_id"],) if execution.get("exec_id") else ()
    on_table, rate = outcome, None
    if outcome == "correct" and label.get("family") in RATE_FAMILIES:
        if fresh_runner is None:
            raise ContractError("this question needs a runner for the fresh table sets")
        decided = run_rate(code, digest, question_id, fresh_sets(fresh_labels, question_id),
                           fresh_runner, mode)
        outcome, reason, rate = decided.outcome, decided.reason, decided.rate
        exec_ids += decided.exec_ids
    graded = Grade(outcome, reason, on_table, null_finding, rate, exec_ids)
    if cache is not None:
        cache[key] = graded
    return graded
