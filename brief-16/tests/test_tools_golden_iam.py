"""The IAM check of the golden files with a small local evaluator instead of AWS.

The evaluator knows only what these policies use. It shows that the cases and the policies agree; whether IAM
agrees too is what tools/check_golden.py asks AWS.
"""

from __future__ import annotations

import json
import re

import pytest

from bootstrap import rules
from tools import check_golden

ACCOUNT = "1" * 12  # built here, so that no file holds 12 digits


def matches(pattern: str, value: str) -> bool:
    pattern = re.escape(pattern).replace(r"\*", ".*").replace(r"\?", ".")
    return re.fullmatch(pattern, value, re.IGNORECASE | re.DOTALL) is not None


def condition_holds(condition: dict, context: dict) -> bool:
    for operator, keys in condition.items():
        for key, wanted in keys.items():
            values = rules.as_list(wanted)
            if operator in ("StringEquals", "ForAnyValue:StringEquals"):
                holds = context.get(key) in values
            elif operator == "StringNotEquals":
                holds = context.get(key) not in values  # true without the key, as in IAM
            elif operator == "StringLike":
                holds = key in context and any(matches(w, context[key]) for w in values)
            else:
                raise NotImplementedError(operator)
            if not holds:
                return False
    return True


def decide(policies: list[dict], action: str, resource: str, context: dict) -> str:
    result = "implicitDeny"
    for s in (s for policy in policies for s in policy["Statement"]):
        if "NotAction" in s:
            hit = not any(matches(a, action) for a in rules.as_list(s["NotAction"]))
        else:
            hit = any(matches(a, action) for a in rules.as_list(s["Action"]))
        if hit and "NotResource" in s:
            hit = not any(matches(r, resource) for r in rules.as_list(s["NotResource"]))
        elif hit:
            hit = any(matches(r, resource) for r in rules.as_list(s["Resource"]))
        if hit and condition_holds(s.get("Condition", {}), context):
            if s["Effect"] == "Deny":
                return "explicitDeny"
            result = "allowed"
    return result


class Iam:
    def simulate_custom_policy(self, PolicyInputList, ActionNames, ResourceArns, ContextEntries):  # noqa: N803
        assert rules.ACCOUNT not in "".join([*PolicyInputList, *ResourceArns])
        context = {entry["ContextKeyName"]: entry["ContextKeyValues"][0] for entry in ContextEntries}
        decision = decide([json.loads(p) for p in PolicyInputList], ActionNames[0], ResourceArns[0], context)
        return {"EvaluationResults": [{"EvalDecision": decision}]}


class Analyzer:
    def __init__(self, findings=()):
        self.findings, self.calls = list(findings), []

    def get_paginator(self, name):
        assert name == "validate_policy"
        return self

    def paginate(self, **request):
        self.calls.append(request)
        return [{"findings": self.findings}]


def test_every_case_is_as_expected_and_the_account_is_not_printed(capsys):
    bad = check_golden.simulate(Iam(), *rules.load(), ACCOUNT)
    output = capsys.readouterr().out
    assert bad == 0, output
    assert ACCOUNT not in output


def test_every_own_role_has_cases_of_both_kinds():
    for role in rules.OWN_ROLES:
        assert {"allowed", "explicitDeny", "implicitDeny"} <= {case[4] for case in check_golden.CASES if case[0] == role}


@pytest.mark.parametrize(("role", "sid"), [
    (rules.APPLY, "DenyIamWrites"), (rules.APPLY, "DenyOtherCallersOfFunctions"), (rules.PLAN, "DenyIam"),
    (rules.EVAL, "DenyOtherModels"), (rules.OPERATOR, "DenyReadingHoldout"),
])
def test_a_lost_guard_is_found(role, sid):
    roles, managed = rules.load()
    policy = roles[role]["inline_policies"][role]
    kept = [s for s in policy["Statement"] if s["Sid"] != sid]
    assert len(kept) == len(policy["Statement"]) - 1
    policy["Statement"] = kept
    assert check_golden.simulate(Iam(), roles, managed, ACCOUNT) > 0


def test_every_policy_is_checked_and_a_warning_counts(capsys):
    roles, managed = rules.load()
    analyzer = Analyzer()
    assert check_golden.validate(analyzer, roles, managed, ACCOUNT) == 0
    assert len(analyzer.calls) == 2 * len(roles) + len(managed)
    finding = {"findingType": "WARNING", "issueCode": "X", "findingDetails": f"arn:aws:iam::{ACCOUNT}:role/x"}
    assert check_golden.validate(Analyzer([finding]), roles, managed, ACCOUNT) == len(analyzer.calls)
    assert ACCOUNT not in capsys.readouterr().out


def test_the_profile_is_required():
    with pytest.raises(SystemExit):
        check_golden.main([])
