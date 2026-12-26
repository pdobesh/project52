"""Check an answer of the sandbox as untrusted input. Pure functions, standard library only.

A program can answer in place of the handler through the Lambda runtime API, so every field is
checked. A well-formed answer that the program forged for its own ``exec_id`` passes: it weighs as
much as its own ``emit``.

``redact`` removes access keys printed whole, by their shape: the analyst does not know the keys of the
sandbox. An encoded or split key passes, and so does one glued to other base64 characters.
"""

from __future__ import annotations

import json
import re

from . import canon

SCHEMA_RESPONSE = "sandbox-response/v1"
MAX_RESPONSE_BYTES = 1_000_000
MAX_STDOUT_BYTES = 65536
MAX_RUN_LOG_BYTES = 262144
MAX_MEMORY_MB = 2048
STATUSES = ("ok", "error", "timeout", "memory", "output_limit", "invalid_result")
FIELDS = frozenset({
    "schema", "exec_id", "code_sha256", "exit_status", "exit_detail", "result_vars", "run_log",
    "stdout", "stdout_truncated", "duration_ms", "peak_memory_mb", "python_version",
    "leftover_processes"})
REDACTED = "<REDACTED>"
KEY_PATTERNS = (
    re.compile(r"(?:AKIA|ASIA)[A-Z0-9]{16}"),
    re.compile(r"(?:IQoJ|FwoG|FQoG)[A-Za-z0-9/+=]{80,}"),  # the shape of a session token
    # A bare secret access key: exactly 40 base64 characters with both cases. No digit is asked for,
    # because a real key can have none. Hex digests have one case and stay.
    re.compile(r"(?<![A-Za-z0-9/+])(?=[A-Za-z0-9/+]{0,39}[A-Z])(?=[A-Za-z0-9/+]{0,39}[a-z])"
               r"[A-Za-z0-9/+]{40}(?![A-Za-z0-9/+])"),
)


class ResponseError(ValueError):
    """The answer is not ``sandbox-response/v1``. The caller records ``invalid_result``."""


def redact(value, secrets=()):
    """``value`` with access keys replaced, in every string of a nested object.

    ``secrets`` are exact values to remove, such as the secret key and the session token of the
    function's own environment.
    """
    if isinstance(value, str):
        for secret in secrets:
            if secret:
                value = value.replace(secret, REDACTED)
        for pattern in KEY_PATTERNS:
            value = pattern.sub(REDACTED, value)
        return value
    if isinstance(value, dict):
        return {redact(k, secrets): redact(v, secrets) for k, v in value.items()}
    if isinstance(value, list):
        return [redact(v, secrets) for v in value]
    return value


def _pairs(pairs):
    found = dict(pairs)
    if len(found) != len(pairs):
        raise ResponseError("duplicate_key")
    return found


def _constant(_):
    raise ResponseError("not_finite")


def _need(condition, code: str) -> None:
    if not condition:
        raise ResponseError(code)


def check(raw: bytes, *, exec_id: str, code_sha256: str, caller_ms: int, secrets=()) -> dict:
    """The checked and redacted answer, or ``ResponseError`` with a code of the reason.

    The caller reads at most ``MAX_RESPONSE_BYTES + 1`` bytes. ``caller_ms`` is the time that the
    caller measured around the invocation.
    """
    _need(len(raw) <= MAX_RESPONSE_BYTES, "too_large")
    try:
        body = json.loads(raw.decode("utf-8"), object_pairs_hook=_pairs, parse_constant=_constant)
    except ResponseError:
        raise
    except (ValueError, RecursionError):
        raise ResponseError("not_json") from None
    _need(isinstance(body, dict) and set(body) == FIELDS, "fields")
    _need(body["schema"] == SCHEMA_RESPONSE, "schema")
    _need(body["exec_id"] == exec_id, "exec_id")
    _need(body["code_sha256"] == code_sha256, "code_sha256")
    status = body["exit_status"]
    _need(isinstance(status, str) and status in STATUSES, "exit_status")
    detail = body["exit_detail"]
    _need(detail is None or isinstance(detail, str) and len(detail) <= canon.MAX_STRING,
          "exit_detail")
    try:
        if status == "ok":
            result = canon.result_vars(body["result_vars"])
            _need(type(result.get("answer")) in (int, float), "answer")
        else:
            _need(body["result_vars"] is None, "result_vars")
            result = None
        log = None if body["run_log"] is None else canon.run_log(body["run_log"])
        _need(log is None or len(canon.canonical_bytes(log)) <= MAX_RUN_LOG_BYTES, "run_log")
        stdout = body["stdout"]
        _need(isinstance(stdout, str) and len(stdout.encode("utf-8")) <= MAX_STDOUT_BYTES, "stdout")
        # A lone surrogate is valid in JSON text but cannot be encoded by the caller.
        json.dumps([detail, result, log], ensure_ascii=False).encode("utf-8")
    except (canon.CanonError, UnicodeError, RecursionError, OverflowError):
        raise ResponseError("values") from None
    _need(type(body["stdout_truncated"]) is bool, "stdout_truncated")
    duration = body["duration_ms"]
    _need(type(duration) is int and 0 <= duration <= caller_ms, "duration_ms")
    memory = body["peak_memory_mb"]
    _need(memory is None or type(memory) in (int, float) and 0 <= memory <= MAX_MEMORY_MB,
          "peak_memory_mb")
    version = body["python_version"]
    _need(isinstance(version, str) and re.fullmatch(r"3\.12\.[0-9]{1,3}", version), "python_version")
    _need(type(body["leftover_processes"]) is int
          and 0 <= body["leftover_processes"] <= canon.MAX_SAFE_INTEGER,
          "leftover_processes")
    body.update(result_vars=redact(result, secrets), run_log=redact(log, secrets),
                stdout=redact(stdout, secrets), exit_detail=redact(detail, secrets))
    return body
