"""Golden files and rules of the policies that Brief 20 hands in to the bootstrap. No AWS, no Terraform."""

import copy
import json
import re

import pytest
import yaml

import render_b20

NAMES = {
    "rl-ds-fn-sandbox", "rl-ds-fn-analyst", "rl-ds-ci-sandbox",
    "rl-ds-ci-plan.brief-20", "rl-ds-ci-apply.brief-20", "rl-ds-ci-eval.brief-20", "rl-ds-operator.brief-20",
}
OWN_ROLES = {"rl-ds-fn-sandbox", "rl-ds-fn-analyst", "rl-ds-ci-sandbox"}
LIMIT = 6_144
SANDBOX_ALLOW = {
    "ec2:AssignPrivateIpAddresses", "ec2:CreateNetworkInterface", "ec2:DeleteNetworkInterface",
    "ec2:DescribeNetworkInterfaces", "ec2:DescribeSubnets", "ec2:UnassignPrivateIpAddresses",
    "logs:CreateLogStream", "logs:PutLogEvents",
}
# The only statements with "Resource": "*": the actions have no resource type, or AWS requires it.
STAR = {("rl-ds-fn-sandbox", "NetworkInterfaces"), ("rl-ds-fn-sandbox", "DenyCodeAllButLogs"),
        ("rl-ds-ci-plan.brief-20", "B20Ec2Describe"), ("rl-ds-ci-plan.brief-20", "B20ListOnly"),
        ("rl-ds-ci-apply.brief-20", "B20Ec2Describe"), ("rl-ds-ci-apply.brief-20", "B20ListOnly")}
STAR_WITHOUT_REGION = {("rl-ds-fn-sandbox", "NetworkInterfaces"), ("rl-ds-fn-sandbox", "DenyCodeAllButLogs")}
OWN_TAG = {"aws:ResourceTag/ManagedBy": "20-sandbox", "aws:ResourceTag/Repo": "project52"}
NEW_TAG = {"aws:RequestTag/ManagedBy": "20-sandbox", "aws:RequestTag/Repo": "project52"}
SWITCH = "arn:aws:ssm:eu-north-1:<ACCT>:parameter/rl/ds/agent/enabled"


def as_list(value):
    return value if isinstance(value, list) else [value]


def actions(statement):
    return as_list(statement.get("Action", []))


def problems(name, document):
    """What must never be in a policy of Brief 20."""
    found = []
    size = len(re.sub(r"\s", "", json.dumps(document)).replace("<ACCT>", "0" * 12))
    if size > LIMIT:
        found.append(f"{name}: {size} characters")
    statements = document["Statement"]
    if len({s["Sid"] for s in statements}) != len(statements):
        found.append(f"{name}: a Sid is used twice")
    for s in statements:
        sid = (name, s["Sid"])
        resources = as_list(s["Resource"])
        if any(re.search(r"rl-ds-[A-Za-z0-9_-]*[*?]", r) for r in resources):
            found.append(f"{sid}: rl-ds-*")
        if "*" in resources and sid not in STAR:
            found.append(f"{sid}: Resource *")
        if "*" in resources and sid not in STAR_WITHOUT_REGION and \
                s.get("Condition", {}).get("StringEquals", {}).get("aws:RequestedRegion") != "eu-north-1":
            found.append(f"{sid}: Resource * without the Region")
        if s["Effect"] != "Allow":
            if name not in OWN_ROLES:
                found.append(f"{sid}: a part holds Allow statements only")
            continue
        if "NotAction" in s or "NotResource" in s:
            found.append(f"{sid}: NotAction or NotResource in an Allow")
        if any("*" in a or "?" in a for a in actions(s)):
            found.append(f"{sid}: wildcard in an action")
        if any(a.lower().startswith(("iam:", "sts:", "bedrock")) for a in actions(s)):
            found.append(f"{sid}: IAM, STS or model action")
        if any(a.startswith("s3:") for a in actions(s)) and \
                s.get("Condition", {}).get("StringEquals", {}).get("s3:ResourceAccount") != "<ACCT>":
            found.append(f"{sid}: S3 without s3:ResourceAccount")
        writes = [a for a in actions(s) if a.startswith("ec2:") and not a.startswith(("ec2:Describe", "ec2:Get"))]
        if writes and name != "rl-ds-fn-sandbox":
            equals = s.get("Condition", {}).get("StringEquals", {})
            tagged = OWN_TAG.items() <= equals.items() or NEW_TAG.items() <= equals.items()
            if not tagged and "ec2:CreateAction" not in equals:
                found.append(f"{sid}: a write to EC2 without a condition on our tag")
    if name == "rl-ds-fn-sandbox":
        allowed = {a for s in statements if s["Effect"] == "Allow" for a in actions(s)}
        if allowed != SANDBOX_ALLOW:
            found.append(f"{name}: allows {sorted(allowed ^ SANDBOX_ALLOW)} differently from the list")
    return found


DOCUMENTS = render_b20.templates()


def test_the_seven_policies():
    assert set(DOCUMENTS) == NAMES
    assert {p.stem for p in render_b20.GOLDEN.glob("*.json")} == NAMES


@pytest.mark.parametrize("name", sorted(NAMES))
def test_golden(name):
    golden = (render_b20.GOLDEN / f"{name}.json").read_bytes()
    assert golden == render_b20.golden_text(DOCUMENTS[name]).encode()
    assert not re.search(rb"(?<!\d)\d{12}(?!\d)", golden)


@pytest.mark.parametrize("name", sorted(NAMES))
def test_rules(name):
    assert problems(name, DOCUMENTS[name]) == []


def test_unknown_variable_and_directive_fail():
    with pytest.raises(KeyError):
        render_b20.render('{"a": "${other}"}')
    with pytest.raises(ValueError):
        render_b20.render('{"a": "%{ if true }"}')


def test_code_of_the_sandbox_is_denied_all_but_its_logs():
    deny = [s for s in DOCUMENTS["rl-ds-fn-sandbox"]["Statement"] if s["Effect"] == "Deny"]
    assert len(deny) == 1
    assert sorted(deny[0]["NotAction"]) == ["logs:CreateLogStream", "logs:PutLogEvents"]
    assert deny[0]["Resource"] == "*"
    assert deny[0]["Condition"] == {"ArnEquals": {
        "lambda:SourceFunctionArn": "arn:aws:lambda:eu-north-1:<ACCT>:function:rl-ds-sandbox"}}


def test_operator_touches_only_the_switch():
    statements = {s["Sid"]: s for s in DOCUMENTS["rl-ds-operator.brief-20"]["Statement"]}
    assert set(statements) == {"B20InvokeAnalyst", "B20Switch"}
    assert statements["B20Switch"]["Action"] == ["ssm:GetParameter", "ssm:PutParameter"]
    assert statements["B20Switch"]["Resource"] == SWITCH


def test_apply_holds_the_plan_part_and_every_delete_of_the_stack():
    apply = DOCUMENTS["rl-ds-ci-apply.brief-20"]["Statement"]
    for statement in DOCUMENTS["rl-ds-ci-plan.brief-20"]["Statement"]:
        assert statement in apply
    allowed = {a for s in apply for a in actions(s)}
    assert {"ec2:DeleteSecurityGroup", "ec2:DeleteSubnet", "ec2:DeleteVpc", "lambda:DeleteFunction",
            "logs:DeleteLogGroup", "ssm:DeleteParameter"} <= allowed


def test_plan_part_only_reads():
    for s in DOCUMENTS["rl-ds-ci-plan.brief-20"]["Statement"]:
        assert all(a.split(":")[1].startswith(("Describe", "Get", "List")) for a in actions(s)), s["Sid"]


def planted(name, **statement):
    document = copy.deepcopy(DOCUMENTS[name])
    document["Statement"].append({"Sid": "Planted", "Effect": "Allow", "Resource": "arn:aws:x:y:z:n", **statement})
    return problems(name, document)


@pytest.mark.parametrize("name, statement", [
    ("rl-ds-fn-sandbox", {"Action": "s3:GetObject", "Condition": {"StringEquals": {"s3:ResourceAccount": "<ACCT>"}}}),
    ("rl-ds-ci-eval.brief-20", {"Action": "lambda:InvokeFunction", "Resource": "arn:aws:lambda:r:a:function:rl-ds-*"}),
    ("rl-ds-ci-plan.brief-20", {"Effect": "Deny", "Action": "lambda:GetFunction"}),
    ("rl-ds-ci-apply.brief-20", {"Action": "iam:PassRole"}),
    ("rl-ds-ci-apply.brief-20", {"Action": "ec2:DeleteVpc"}),
    ("rl-ds-ci-apply.brief-20", {"Action": "lambda:GetFunction", "Resource": ["x" * LIMIT]}),
])
def test_planted_fault_is_found(name, statement):
    assert planted(name, **statement)


def test_roles_yaml():
    roles = yaml.safe_load((render_b20.BRIEF / "bootstrap" / "roles.yaml").read_text(encoding="utf-8"))["roles"]
    assert set(roles) == OWN_ROLES
    assert all(role["description"].startswith("Brief 20:") for role in roles.values())
    for name in ("rl-ds-fn-sandbox", "rl-ds-fn-analyst"):
        assert roles[name]["trust"] == [{"service": "lambda.amazonaws.com"}]
    assert roles["rl-ds-ci-sandbox"]["trust"] == [
        {"github": {"ref": "refs/heads/main", "workflow_file": "sandbox-drills.yml"}}]
