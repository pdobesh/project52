"""The two result rows of one attempt and the side record without texts.

Both arms come from the same conversation: `agent_first` ends at the first submission, `agent_verified`
goes on through the layer and its one round of repair. Their tokens and latency overlap: never add them.
"""

from __future__ import annotations

from evalqueue import nova_lite_cost

ARMS = ("agent_first", "agent_verified")


def _row(arm: str, outcome: str, input_tokens: int, output_tokens: int, latency_ms: float) -> dict:
    return {
        "arm": arm,
        "outcome": outcome,
        "is_correct": outcome == "correct",
        "violation": outcome in ("wrong", "trap"),
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "cost_usd": nova_lite_cost(input_tokens, output_tokens),
        "latency_ms": latency_ms,
    }


def build(record, grade, grade_table_only=None) -> tuple[list[dict], dict]:
    """`grade(submission)` returns a Grade; it runs only here, after the conversation, so nothing of it can
    reach the model. A second submission that the layer blocked is graded on its own table only.
    """
    first, second = record.first, record.second
    totals = (record.input_tokens, record.output_tokens, record.latency_ms)
    detail = {
        "n_calls": len(record.calls),
        "calls": record.calls,
        "declared": record.contract is not None,
        "ok_runs": record.ok_runs,
        "accepted_submissions": sum(item is not None for item in (first, second)),
        "exec_ids": list(record.exec_ids),
        "code_sha256s": list(record.code_sha256s),
        "contract_sha256": record.contract_sha256,
        "summary_mismatch_first": bool(first and first.summary_mismatch),
        "finding_codes": [item.get("code") for item in (first.findings if first else [])],
        "replay_ok": first.replay_ok if first else None,
        "finding_first": _finding(first),
        "finding_verified": None,
        "rate_first": None,
        "rate_second": None,
        "blocked_second_outcome": None,
        "input_tokens": record.input_tokens,
        "output_tokens": record.output_tokens,
    }
    if first is None:
        rows = [_row(arm, "no_answer", *totals) for arm in ARMS]
        return rows, detail

    graded = grade(first)
    detail["rate_first"] = _rate(graded)
    if first.verdict == "pass":
        verified = graded.outcome
        detail["finding_verified"] = detail["finding_first"]
    elif second is not None and second.verdict == "pass":
        again = grade(second)
        detail["rate_second"] = _rate(again)
        verified = again.outcome
        detail["finding_verified"] = _finding(second)
    else:
        verified = "escalated"
        if second is not None and grade_table_only is not None:
            detail["blocked_second_outcome"] = grade_table_only(second).outcome
    rows = [
        _row(ARMS[0], graded.outcome, first.input_tokens, first.output_tokens, first.latency_ms),
        _row(ARMS[1], verified, *totals),
    ]
    return rows, detail


def _finding(submission):
    """The delivered finding, only as a boolean: the record holds no value of a program."""
    value = submission.delivered.get("finding") if submission else None
    return value if isinstance(value, bool) else None


def _rate(graded):
    rate = getattr(graded, "rate", None)
    if rate is None:
        return None
    return {"n_run": rate.n_run, "n_findings": rate.n_findings, "n_failures": rate.n_failures}
