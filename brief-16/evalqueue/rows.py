"""Rows a finished attempt may store: eval-result-v1 and predictions-v1. Nothing else, so no prompt or answer."""

from __future__ import annotations

import json
import re

from .base import HEX64, Refused, private_text

OUTCOMES = ("correct", "wrong", "trap", "no_answer", "escalated")
SOURCES = ("sim", "measured", "real")
PREDICTION_ARMS = ("majority", "rules", "model", "llm")
CLASSES = ("cpu_saturation", "memory_leak", "crash_loop", "error_burst", "latency_regression", "queue_lag")
MAX_NAME = 128


def _text(value) -> bool:
    return isinstance(value, str) and 0 < len(value) <= MAX_NAME and "\n" not in value


def _integer(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _number(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and 0 <= value < float("inf")


def _probability(value) -> bool:
    return _number(value) and value <= 1


def _hash(value) -> bool:
    return isinstance(value, str) and HEX64.fullmatch(value) is not None


def _or_null(check):
    return lambda value: value is None or check(value)


def _flag(value) -> bool:
    return isinstance(value, bool)


EVAL_RESULT = {
    "run_id": _text,
    "suite_id": _text,
    "task_id": _text,
    "arm": _text,
    "source": lambda value: value in SOURCES,
    "taskset_sha256": _or_null(_hash),
    "plan_sha256": _or_null(_hash),
    "config_hash": _or_null(_text),
    "trial_no": lambda value: _integer(value) and value >= 1,
    "outcome": lambda value: value in OUTCOMES,
    "is_correct": _flag,
    "violation": _flag,
    "synthetic": _flag,
    "input_tokens": lambda value: _integer(value) and value >= 0,
    "output_tokens": lambda value: _integer(value) and value >= 0,
    "cost_usd": lambda value: isinstance(value, str) and re.fullmatch(r"[0-9]+(\.[0-9]+)?", value) is not None,
    "latency_ms": _or_null(_number),
    "occurred_at": lambda value: isinstance(value, str)
    and re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(\.\d+)?Z", value) is not None,
}

PREDICTION = {
    "taskset_sha256": _hash,
    "task_id": _text,
    "split": _text,
    "arm": lambda value: value in PREDICTION_ARMS,
    "model_id": _text,
    "artefact_sha256": _or_null(_hash),
    "config_hash": _or_null(_text),
    "trial_no": lambda value: _integer(value) and value >= 1,
    "pred": lambda value: value == "abstain" or value in CLASSES,
    "p": _or_null(lambda value: isinstance(value, list) and len(value) == 6 and all(map(_probability, value))),
    "p_max": _or_null(_probability),
    "run_id": _text,
}


def is_prediction(row: dict) -> bool:
    return "pred" in row


def check_row(row: dict) -> None:
    """Refuse a row that does not fit its schema. The message names the field, never the value."""
    if not isinstance(row, dict):
        raise Refused("a result row must be an object")
    fields = PREDICTION if is_prediction(row) else EVAL_RESULT
    missing = sorted(set(fields) - set(row))
    if missing:
        raise Refused(f"result row without {', '.join(missing)}")
    if set(row) - set(fields):
        raise Refused(f"result row with {len(set(row) - set(fields))} field(s) outside the schema")
    for name, check in fields.items():
        if not check(row[name]):
            raise Refused(f"result row: wrong value in {name}")
    if not is_prediction(row) and row["is_correct"] != (row["outcome"] == "correct"):
        raise Refused("result row: is_correct does not match outcome")
    if private_text(dump(row)):
        raise Refused("result row holds an ARN or an account ID")


def dump(row: dict) -> str:
    return json.dumps(row, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)
