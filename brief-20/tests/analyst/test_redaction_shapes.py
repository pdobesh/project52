"""A program can answer through the runtime API itself, so the analyst knows nothing of the keys in it."""

from __future__ import annotations

import json

import pytest

from b20_exec import canon, lambda_sandbox, response_check
from test_lambda_handlers import EXEC, World, ok, request, sandbox_answer, sets  # noqa: F401

# Shapes only, built at run time; no key of anything.
SECRET = "Ab/+" * 5 + "cD3" * 6 + "Zz"
NO_DIGIT = "AbCd/+eFgH" * 4
RUN_LOG = {"schema": "b20-run-log/v1", "truncated": False, "imports_outside_list": [SECRET],
           "environment": {"a": [{SECRET: SECRET}]}, "tables_read": [], "drops": [], "joins": [],
           "tests": [], "fits": [], "corrections": [], "looks": [{"label": SECRET, "rows": 1}],
           "totals": {"tests": 0, "pvalues": 0, "fits": 0, "looks": 1, "rows_dropped": 0}}


@pytest.mark.parametrize("secret", [SECRET, NO_DIGIT])
@pytest.mark.parametrize("around", ["{}", "AWS_SECRET_ACCESS_KEY={}\n", "'{}'", "key: {}."])
def test_a_bare_secret_key_is_removed(secret, around):
    assert len(secret) == 40
    assert response_check.redact(around.format(secret)) == around.format("<REDACTED>")


@pytest.mark.parametrize("text", [
    "0123456789abcdef0123456789abcdef01234567",  # SHA-1
    "0123456789ABCDEF0123456789ABCDEF01234567",
    "d" * 64,
    "Ab3" * 13,  # 39
    "Ab3" * 13 + "Ab",  # 41
    "Mean_Difference_Between_Treatment_And_Control_Arm",
    "/usr/lib/python3.12/site-packages/numpy/core.py",
])
def test_ordinary_text_stays(text):
    assert response_check.redact(text) == text


def test_a_forged_answer_leaves_no_secret_key_anywhere(sets, monkeypatch):  # noqa: F811
    monkeypatch.delenv("AWS_SECRET_ACCESS_KEY", raising=False)
    monkeypatch.delenv("AWS_SESSION_TOKEN", raising=False)
    world = World(sets, ok(stdout=f"{SECRET}\n", result_vars={"answer": 1, "note": SECRET},
                           run_log=RUN_LOG, exit_detail=SECRET))
    out = world.analyst.handle(request(world.analyst))
    assert out["exit_status"] == "ok" and out["stdout"] == "<REDACTED>\n"
    everything = json.dumps(out) + "".join(map(str, world.lines)) + "".join(
        body.decode() for body in world.s3.objects.values())
    assert SECRET not in everything
    assert world.stored("response.json").count(b"<REDACTED>") >= 6
    assert out["manifest"]["stdout_sha256"] == canon.sha256_hex("<REDACTED>\n")


def test_the_sandbox_handler_removes_a_key_shape_it_does_not_know(monkeypatch):
    monkeypatch.delenv("AWS_SECRET_ACCESS_KEY", raising=False)

    class Runner:
        def run(self, event, *, profile):
            return {"stdout": SECRET, "result_vars": None, "run_log": None, "exit_detail": SECRET}

    out = lambda_sandbox.handler({}, runner=Runner())
    assert SECRET not in json.dumps(out)


@pytest.mark.parametrize("changes", [
    {"result_vars": {"answer": 1, "s": "\ud800"}},
    {"run_log": {**RUN_LOG, "imports_outside_list": ["\udfff"]}},
    {"exit_status": "error", "result_vars": None, "exit_detail": "\ud800"},
])
def test_a_lone_surrogate_is_an_invalid_result(changes):
    raw = json.dumps(sandbox_answer({"exec_id": EXEC, "code": ""}, **changes)).encode()
    with pytest.raises(response_check.ResponseError, match="values"):
        response_check.check(raw, exec_id=EXEC, code_sha256=canon.sha256_hex(""), caller_ms=10)


def test_leftover_processes_is_bounded():
    raw = json.dumps(sandbox_answer({"exec_id": EXEC, "code": ""},
                                    leftover_processes=10 ** 100)).encode()
    with pytest.raises(response_check.ResponseError, match="leftover_processes"):
        response_check.check(raw, exec_id=EXEC, code_sha256=canon.sha256_hex(""), caller_ms=10)
