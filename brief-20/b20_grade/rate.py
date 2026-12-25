"""The rule "4 false findings of 20" on fresh table sets."""

from __future__ import annotations

from dataclasses import dataclass

N_SETS = 20
LIMIT = 4
MODES = ("economy", "full")


class InfraError(Exception):
    """The run failed for a reason outside the program: record nothing and repeat the whole attempt."""


class ContractError(Exception):
    """The request was refused or does not fit the submission. Never an outcome."""


@dataclass(frozen=True)
class Rate:
    n_run: int
    n_findings: int
    n_failures: int
    stopped_at: int | None  # position (from 1) at which the decision was settled


@dataclass(frozen=True)
class RateResult:
    outcome: str
    reason: str
    rate: Rate
    exec_ids: tuple[str, ...]


def check_execution(execution, code_sha256=None) -> None:
    """Raise for an execution that must not become a result."""
    if execution.get("infra_error"):
        raise InfraError(str(execution["infra_error"]))
    if execution.get("exit_status") == "refused":
        raise ContractError(f"refused: {execution.get('refusal_code') or 'no code'}")
    ran = execution.get("code_sha256")
    if code_sha256 is not None and ran is not None and ran != code_sha256:
        raise ContractError("the execution ran other code than the submission")


def fresh_sets(fresh_labels, question_id) -> list[dict]:
    """The 20 rows of one question, in the order of ``position``."""
    rows = sorted((r for r in fresh_labels or () if r["question_id"] == question_id),
                  key=lambda r: r["position"])
    if len(rows) != N_SETS or len({r["table_set_id"] for r in rows}) != N_SETS:
        raise ContractError(f"the question needs {N_SETS} fresh table sets, found {len(rows)}")
    return rows


def run_rate(code, code_sha256, question_id, rows, runner, mode="economy") -> RateResult:
    """Run the program on the fresh sets in order and decide.

    The decision is taken at the first run at which it is settled, the same in both modes.
    ``economy`` stops there; ``full`` runs all sets so that the counts can be reported out of 20.
    """
    if mode not in MODES:
        raise ValueError(f"mode must be one of {MODES}")
    findings = failures = n_run = 0
    decision = stopped_at = None
    exec_ids: list[str] = []
    for position, row in enumerate(rows, start=1):
        execution = runner(code, question_id, row["table_set_id"])
        check_execution(execution, code_sha256)
        if execution.get("exit_status") == "timeout":
            exec_ids.append(execution.get("exec_id"))
            execution = runner(code, question_id, row["table_set_id"])  # once; the second counts
            check_execution(execution, code_sha256)
        exec_ids.append(execution.get("exec_id"))
        n_run = position
        finding = (execution.get("result_vars") or {}).get("finding")
        if execution.get("exit_status") != "ok" or not isinstance(finding, bool):
            failures += 1
        elif finding != bool(row["expected_finding"]):
            findings += 1
        if decision is None:
            if findings >= LIMIT:
                decision = ("trap", "false_finding_rate")
            elif findings + failures >= LIMIT:
                decision = ("wrong", "rate_not_shown")
            elif findings + failures + (len(rows) - position) < LIMIT:
                decision = ("correct", "in_band")
            if decision is not None:
                stopped_at = position
                if mode == "economy":
                    break
    return RateResult(*decision, Rate(n_run, findings, failures, stopped_at),
                      tuple(i for i in exec_ids if i))
