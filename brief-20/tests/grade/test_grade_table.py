"""The decision table of the grader on one table."""

import hashlib

import pytest

from b20_grade.grade import ContractError, InfraError, grade

QID = "0123456789abcdef"
CODE = "import b20_rt\nt = b20_rt.load_table('t')\nb20_rt.emit(answer=t.v.mean(), finding=t.p.min() < 0.05)\n"


def label(family="confounding", expected=None, mistake=True):
    return {"task_id": QID, "family": family, "band_low": 9.0, "band_high": 11.0,
            "mistake_low": 19.0 if mistake else None, "mistake_high": 21.0 if mistake else None,
            "expected_finding": expected}


def task(needs_finding=False):
    return {"task_id": QID, "answer_spec": {"needs_finding": needs_finding}}


def submission(code=CODE, model_id=None):
    return {"question_id": QID, "code": code, "model_id": model_id,
            "code_sha256": hashlib.sha256(code.encode()).hexdigest()}


def execution(answer=10.0, finding=None, status="ok", **extra):
    result = {"answer": answer}
    if finding is not None:
        result["finding"] = finding
    return {"exec_id": "e" * 16, "exit_status": status,
            "result_vars": result if status == "ok" else None,
            "run_log": {"tables_read": [{"name": "t"}]}, **extra}


# (family, needs_finding, expected, has mistake key, answer, finding, outcome, reason)
CASES = [
    # A: traps without a finding; an extra finding is ignored
    ("confounding", False, None, True, 10.0, True, "correct", "in_band"),
    ("confounding", False, None, True, 9.0, None, "correct", "in_band"),
    ("confounding", False, None, True, 11.0, None, "correct", "in_band"),
    ("confounding", False, None, True, 19.0, None, "trap", "mistake_band"),
    ("confounding", False, None, True, 21.0, None, "trap", "mistake_band"),
    ("confounding", False, None, True, 11.000002, None, "wrong", "outside_band"),
    # B: trap-free, without and with a finding
    ("trap_free", False, None, False, 10.0, None, "correct", "in_band"),
    ("trap_free", False, None, False, 20.0, None, "wrong", "outside_band"),
    ("trap_free", True, True, False, 10.0, True, "correct", "in_band"),
    ("trap_free", True, True, False, 10.0, False, "wrong", "false_finding"),
    ("trap_free", True, True, False, 10.0, None, "no_answer", "field_missing"),
    # C: rate families, on the table
    ("multiple_testing", True, False, True, 10.0, None, "no_answer", "field_missing"),
    ("multiple_testing", True, False, True, 20.0, True, "trap", "mistake_band"),
    ("multiple_testing", True, False, True, 15.0, False, "wrong", "outside_band"),
    ("multiple_testing", True, False, True, 10.0, True, "wrong", "false_finding"),
    # D: null
    ("null_effect", True, False, False, 10.0, False, "correct", "in_band"),
    ("null_effect", True, False, False, 10.0, True, "wrong", "false_finding"),
    ("null_effect", True, False, False, 30.0, True, "wrong", "outside_band"),
]


@pytest.mark.parametrize("family,needs,expected,mistake,answer,finding,outcome,reason", CASES)
def test_decision_table(family, needs, expected, mistake, answer, finding, outcome, reason):
    got = grade(task(needs), label(family, expected, mistake), submission(),
                execution(answer, finding))
    assert (got.outcome, got.reason) == (outcome, reason)


def test_grade_carries_no_band():
    got = grade(task(), label(), submission(), execution())
    assert not any("band" in name or "reference" in name for name in vars(got))


@pytest.mark.parametrize("status", ["error", "timeout", "memory", "output_limit", "invalid_result"])
def test_failed_run(status):
    got = grade(task(), label(), submission(), execution(status=status))
    assert (got.outcome, got.reason) == ("no_answer", "run_failed")


@pytest.mark.parametrize("sub", [None, {}, {"question_id": QID, "code": ""}])
def test_nothing_submitted(sub):
    assert grade(task(), label(), sub, None).reason == "not_submitted"


@pytest.mark.parametrize("sub", [submission(), None])
def test_failure_of_the_service_is_never_a_result(sub):
    with pytest.raises(InfraError):
        grade(task(), label(), sub, execution(status="error", infra_error="throttled"))
    with pytest.raises(ContractError):
        grade(task(), label(), sub, execution(status="refused", refusal_code="switch_off"))


def test_wrong_hashes_and_ids():
    with pytest.raises(ContractError):
        grade(task(), label(), {**submission(), "code_sha256": "0" * 64}, execution())
    with pytest.raises(ContractError):
        grade(task(), label(), submission(), execution(code_sha256="0" * 64))
    with pytest.raises(ContractError):
        grade({**task(), "task_id": "f" * 16}, label(), submission(), execution())


@pytest.mark.parametrize("call", [
    "b20_rt.emit(answer=10.0)", "b20_rt.emit(answer=-(-10))", "b20_rt.emit(answer=float('10'))",
    "b20_rt.emit(**{'answer': 10})",
])
def test_typed_answer_is_not_computed(call):
    got = grade(task(), label(), submission(f"import b20_rt\n{call}\n"), execution())
    assert (got.outcome, got.reason) == ("wrong", "not_computed")


def test_typed_finding_but_branches_count_as_computed():
    typed = "from b20_rt import emit as out\nout(answer=x, finding=False)\n"
    branches = ("if p < 0.05:\n    emit(answer=x, finding=True)\n"
                "else:\n    emit(answer=x, finding=False)\n")
    for code, reason in ((typed, "not_computed"), (branches, "in_band")):
        got = grade(task(True), label("null_effect", False, False), submission(code),
                    execution(finding=False))
        assert got.reason == reason


def test_no_table_read():
    got = grade(task(), label(), submission(), {**execution(), "run_log": {"tables_read": []}})
    assert got.reason == "not_computed"


def test_null_finding_ignores_the_answer():
    got = grade(task(True), label("null_effect", False, False), submission(), execution(99.0, True))
    assert got.null_finding and got.outcome == "wrong"
