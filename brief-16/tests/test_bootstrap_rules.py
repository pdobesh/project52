"""The bootstrap against bootstrap/rules.py: the golden files pass, and each forbidden thing is refused."""

from __future__ import annotations

import copy
import json
import re

import pytest
import yaml

from bootstrap import golden, rules

APPLY, PLAN, EVAL, OPERATOR = rules.APPLY, rules.PLAN, rules.EVAL, rules.OPERATOR
APPLY_PART, PLAN_PART, OPERATOR_PART = f"{APPLY}-brief-16", f"{PLAN}-brief-16", f"{OPERATOR}-brief-16"
OWN = {"StringEquals": {"s3:ResourceAccount": rules.ACCOUNT}}
FUNCTION = f"arn:aws:lambda:eu-north-1:{rules.ACCOUNT}:function:"
TABLE = f"arn:aws:dynamodb:eu-north-1:{rules.ACCOUNT}:table/"
RUNS = f"arn:aws:s3:::rl-ds-runs-{rules.ACCOUNT}-eu-north-1"


@pytest.fixture
def documents():
    return copy.deepcopy(rules.load())


def add(documents, policy: str, **statement) -> dict:
    roles, managed = documents
    target = managed[policy]["policy"] if policy in managed else roles[policy]["inline_policies"][policy]
    target["Statement"].append({"Sid": "Added", "Effect": "Allow", **statement})
    return target["Statement"][-1]


def added_problems(documents) -> list[str]:
    """What the change of a test adds. What is wrong in the files already is the business of the first test below."""
    before = rules.problems(*rules.load())
    return [problem for problem in rules.problems(*documents) if problem not in before]


def refused(documents, text: str) -> None:
    found = added_problems(documents)
    assert any(text in problem for problem in found), found


# --- what is there now -------------------------------------------------------------------------------


def test_the_golden_files_are_acceptable(documents):
    assert rules.problems(*documents) == []


def test_the_files_of_all_briefs_are_acceptable():
    assert rules.template_problems() == []


def test_every_role_of_every_brief_has_a_golden_file(documents):
    names = set()
    for brief in rules.BRIEFS:
        path = rules.REPOSITORY / f"brief-{brief}/bootstrap/roles.yaml"
        if path.is_file():
            names |= set(yaml.safe_load(path.read_text(encoding="utf-8"))["roles"])
    assert names == set(documents[0])


def test_golden_files_hold_no_account():
    for path in rules.GOLDEN.rglob("*.json"):
        assert not re.search(r"(?<![0-9])\d{12}(?![0-9])", path.read_text(encoding="utf-8")), path.name


def test_nothing_of_project51_is_left():
    folders = (rules.HERE, rules.REPOSITORY / "tools", rules.REPOSITORY / "brief-16/tools")
    words = re.compile("rl-" + "data|/rl/" + "data/|--duration-seconds [0-9]")
    for path in (p for folder in folders for p in folder.rglob("*") if p.suffix in {".tf", ".py", ".sh", ".yaml", ".json", ".tftpl", ".hcl", ".md"}):
        if ".terraform" in path.parts or path.name == "mask.py":  # mask.py is taken over unchanged
            continue
        assert not words.search(path.read_text(encoding="utf-8")), path.name


def test_the_workflows_have_the_names_that_the_trust_expects():
    folder = rules.REPOSITORY / ".github/workflows"
    text = (folder / "terraform.yml").read_text(encoding="utf-8")
    assert re.search(rf"^name: {rules.PULL_REQUEST_WORKFLOW}$", text, re.MULTILINE)
    assert (folder / "evals-live.yml").is_file()


def test_sessions(documents):
    assert {n: r["max_session_duration"] for n, r in documents[0].items() if n in rules.OWN_ROLES} == {
        PLAN: 3600, APPLY: 3600, EVAL: 21_600, OPERATOR: 3600}


def test_what_the_queue_may_do(documents):
    allowed = [s for s in documents[0][EVAL]["inline_policies"][EVAL]["Statement"] if s["Effect"] == "Allow"]
    assert {s["Sid"]: rules.as_list(s["Resource"]) for s in allowed} == {
        "InvokeNovaLite": [rules.NOVA_LITE],
        "Lease": [TABLE + "rl-ds-locks"],
        "Budget": [TABLE + "rl-ds-budget"],
        "ReadRpmCap": [f"arn:aws:ssm:eu-north-1:{rules.ACCOUNT}:parameter/rl/ds/bedrock/rpm_cap"],
        "RunFiles": [f"{RUNS}/runs/brief-{n}/*" for n in (16, 17, 18, 20)],
        "ListRuns": [RUNS],
    }


def test_the_operator_only_reads_without_the_parts(documents):
    allowed = [s for s in documents[0][OPERATOR]["inline_policies"][OPERATOR]["Statement"] if s["Effect"] == "Allow"]
    actions = {a.split(":")[1] for s in allowed for a in rules.as_list(s["Action"])}
    assert all(a.startswith(("Get", "List", "Describe", "Query")) for a in actions)


# --- sessions, names and attachments -----------------------------------------------------------------


@pytest.mark.parametrize(("role", "seconds"), [(APPLY, 21_600), (EVAL, 3600), (EVAL, 43_200)])
def test_another_session_length_is_refused(documents, role, seconds):
    documents[0][role]["max_session_duration"] = seconds
    refused(documents, f"{role}: path /rl/ds/")


def test_an_unknown_or_missing_role_is_refused(documents):
    documents[0]["rl-ds-ci-extra"] = copy.deepcopy(documents[0][EVAL])
    refused(documents, "rl-ds-ci-extra: not a role of ds-interfaces-v1.md")
    del documents[0][EVAL]
    refused(documents, f"{EVAL}: the role is missing")


def test_attachments_agree(documents):
    documents[0][EVAL]["managed_policies"] = [APPLY_PART]
    refused(documents, f"{EVAL}: attached managed policies")


def test_a_managed_policy_belongs_to_one_role(documents):
    documents[1][APPLY_PART]["attached_to"] = sorted([APPLY, PLAN])
    refused(documents, "attached to that role only")


# --- iam:PassRole ------------------------------------------------------------------------------------


def pass_role(documents) -> dict:
    return documents[1][rules.PASS_ROLE]["policy"]["Statement"][0]


@pytest.mark.parametrize("change", [
    {"Resource": f"arn:aws:iam::{rules.ACCOUNT}:role/rl/ds/*"},
    {"Resource": f"arn:aws:iam::{rules.ACCOUNT}:role/rl/ds/rl-ds-*"},
    {"Condition": {}},
    {"Condition": {"StringEquals": {"iam:PassedToService": ["lambda.amazonaws.com", "ec2.amazonaws.com"]}}},
    {"Action": ["iam:PassRole", "iam:CreateRole"]},
])
def test_a_wider_pass_role_is_refused(documents, change):
    pass_role(documents).update(change)
    refused(documents, "one statement, for roles rl-ds-fn-* and Lambda only")


@pytest.mark.parametrize("holders", [[APPLY], [APPLY, EVAL, OPERATOR], [APPLY, PLAN]])
def test_pass_role_goes_to_two_roles(documents, holders):
    documents[1][rules.PASS_ROLE]["attached_to"] = holders
    refused(documents, "to no other role")


@pytest.mark.parametrize("policy", [APPLY, EVAL, PLAN_PART])
def test_a_second_pass_role_is_refused(documents, policy):
    add(documents, policy, Action="iam:PassRole", Resource=rules.FUNCTION_ROLE_PATTERN)
    refused(documents, "iam:PassRole is allowed in 2 statements")
    refused(documents, "no IAM or STS action")


# --- the parts of the briefs -------------------------------------------------------------------------


GOOD = {"Sid": "Added", "Effect": "Allow", "Action": "lambda:InvokeFunction", "Resource": FUNCTION + "rl-ds-analyst"}


def test_a_good_part_is_accepted(documents):
    add(documents, OPERATOR_PART, **GOOD)
    assert added_problems(documents) == []


@pytest.mark.parametrize(("change", "text"), [
    ({"Effect": "Deny"}, "Allow statements only"),
    ({"Action": "iam:PassRole"}, "no IAM or STS action in a part"),
    ({"Action": "IAM:GetRole"}, "no IAM or STS action in a part"),
    ({"Action": "sts:AssumeRole"}, "no IAM or STS action in a part"),
    ({"Resource": FUNCTION + "rl-ds-*"}, "never rl-ds-*"),
    ({"Resource": FUNCTION + "rl-ds-model-?"}, "never rl-ds-*"),
])
def test_a_part_that_breaks_a_rule_is_refused(documents, change, text):
    add(documents, OPERATOR_PART, **{**GOOD, **change})
    refused(documents, text)


def hand_in(tmp_path, name: str, content: str) -> list[str]:
    folder = tmp_path / "brief-17/bootstrap/policies"
    folder.mkdir(parents=True)
    (folder / name).write_text(content, encoding="utf-8")
    return rules.template_problems(tmp_path)


def statement(**change) -> str:
    return json.dumps({"Statement": [{**GOOD, "Resource": "arn:${partition}:lambda:${region}:${account_id}:function:rl-ds-model", **change}]})


def test_good_files_are_accepted(tmp_path):
    assert hand_in(tmp_path / "a", "rl-ds-operator.brief-17.json.tftpl", statement()) == []
    assert hand_in(tmp_path / "b", "rl-ds-fn-model.json.tftpl", statement()) == []


@pytest.mark.parametrize(("name", "content", "text"), [
    ("rl-ds-operator.brief-17.json.tftpl", statement(Effect="Deny"), "Allow statements only"),
    ("rl-ds-operator.brief-17.json.tftpl", statement(Action=["s3:GetObject", "iam:PassRole"]), "no IAM or STS action"),
    ("rl-ds-operator.brief-17.json.tftpl", statement(Resource="arn:${partition}:s3:::rl-ds-*"), "never rl-ds-*"),
    ("rl-ds-operator.brief-17.json.tftpl", statement(Resource="${upper(region)}"), "no directive"),
    ("rl-ds-operator.brief-17.json.tftpl", statement(Resource="%{ if true }x%{ endif }"), "no directive"),
    ("rl-ds-operator.brief-18.json.tftpl", statement(), "does not read"),
    ("rl-ds-fn-model.brief-17.json.tftpl", statement(), "a role of Brief 16 only"),
    ("rl-ds-fn-decide.json.tftpl", statement(), "to no brief, or to another one"),
    ("rl-ds-ci-eval.json.tftpl", statement(), "to no brief, or to another one"),
    ("rl-ds-fn-new.json.tftpl", statement(), "to no brief, or to another one"),
])
def test_files_that_break_a_rule_are_refused(tmp_path, name, content, text):
    found = hand_in(tmp_path, name, content)
    assert any(text in problem for problem in found), found


# --- single statements -------------------------------------------------------------------------------


@pytest.mark.parametrize("resource", [
    "arn:aws:lambda:eu-north-1:<ACCT>:function:*",
    "arn:aws:lambda:eu-north-1:<ACCT>:*",
    "arn:aws:*:eu-north-1:<ACCT>:function:rl-ds-model",
    "arn:aws:lambda:eu-west-1:<ACCT>:function:rl-ds-model",
    "arn:aws:lambda:eu-north-1:*:function:rl-ds-model",
    "arn:aws:lambda:eu-north-1:<OTHER>:function:rl-ds-model",
    "arn:aws:lambda:eu-north-1:<ACCT>:function:rl-other-model",
    "arn:aws:logs:eu-north-1:<ACCT>:log-group:/aws/lambda/rl-ds-*",
    "arn:aws:dynamodb:eu-north-1:<ACCT>:table/*",
    "arn:aws:ssm:eu-north-1:<ACCT>:parameter/rl/ds/*",
    "arn:aws:s3:::rl-ds-*",
    "arn:aws:s3:::rl-ds-runs-<ACCT>-eu-north-1/*",
    "arn:aws:s3:::rl-ds-runs-<ACCT>-eu-north-1/*/x",
    "arn:aws:s3:::some-other-bucket/x/*",
    "arn:aws:s3:::tfstate-<ACCT>-eu-north-1/project52/brief-16/bootstrap/terraform.tfstate",
    "arn:aws:s3:::tfstate-<ACCT>-eu-north-1/project51/x/*",
    "*",
])
def test_a_resource_is_named(documents, resource):
    before = len(rules.problems(*documents))
    add(documents, APPLY_PART, Action="service:Operation", Resource=resource, Condition=OWN)
    assert len(rules.problems(*documents)) > before


@pytest.mark.parametrize("resource", [
    "arn:aws:lambda:eu-north-1:<ACCT>:function:rl-ds-model:*",
    "arn:aws:logs:eu-north-1:<ACCT>:log-group:/aws/lambda/rl-ds-model:*",
    "arn:aws:cloudwatch:eu-north-1:<ACCT>:alarm:rl-ds-model-errors",
    "arn:aws:ssm:eu-north-1:<ACCT>:parameter/rl/ds/model/enabled",
    "arn:aws:s3:::rl-ds-registry-<ACCT>-eu-north-1/packages/17-serve/*",
])
def test_a_named_resource_is_accepted(documents, resource):
    add(documents, APPLY_PART, Action="service:Operation", Resource=resource, Condition=OWN)
    assert added_problems(documents) == []


def test_only_plan_and_apply_use_the_state(documents):
    add(documents, OPERATOR_PART, Action="s3:GetObject", Condition=OWN, Resource=rules.STATE_BUCKET + "/project52/brief-16/16-base/terraform.tfstate")
    refused(documents, "use the state bucket")


def test_other_forms_of_an_allow_are_refused(documents):
    added = add(documents, APPLY_PART, NotAction="s3:GetObject", Resource=RUNS)
    refused(documents, "never NotAction")
    del added["NotAction"]
    added["Action"] = "s3:*"
    refused(documents, "wildcard in an action")


def test_iam_reads_stay_in_the_base(documents):
    add(documents, EVAL, Action="iam:GetRole", Resource=rules.FUNCTION_ROLE_PATTERN)
    refused(documents, f"{EVAL}/Added: no IAM or STS action")


def test_s3_names_the_account(documents):
    add(documents, APPLY_PART, Action="s3:GetObject", Resource=RUNS + "/x/*")
    refused(documents, "needs s3:ResourceAccount")


@pytest.mark.parametrize(("policy", "resource"), [
    (EVAL, "arn:aws:bedrock:eu-north-1::foundation-model/amazon.nova-pro-v1:0"),
    (EVAL, "arn:aws:bedrock:eu-north-1::foundation-model/*"),
    (EVAL, [rules.NOVA_LITE, "arn:aws:bedrock:eu-west-1::foundation-model/amazon.nova-lite-v1:0"]),
    (OPERATOR_PART, rules.NOVA_LITE),
])
def test_one_model_and_one_role_that_calls_it(documents, policy, resource):
    add(documents, policy, Action="bedrock:InvokeModel", Resource=resource)
    refused(documents, "only Nova Lite")


@pytest.mark.parametrize("condition", [
    {}, {"StringEquals": {"lambda:Principal": "*"}}, {"StringLike": {"lambda:Principal": "events.amazonaws.com"}}, {"StringEquals": {"lambda:Principal": ["events.amazonaws.com", "s3.amazonaws.com"]}}])
def test_add_permission_names_the_caller(documents, condition):
    added = add(documents, APPLY_PART, Action="lambda:AddPermission", Resource=FUNCTION + "rl-ds-monitor", Condition=condition)
    refused(documents, "needs lambda:Principal")
    added["Condition"] = {"StringEquals": {"lambda:Principal": "events.amazonaws.com"}}
    assert added_problems(documents) == []
    s = {**added, "Resource": FUNCTION + "rl-ds-monitor"}
    assert rules.statement_problems("rl-ds-fn-monitor", ("rl-ds-fn-monitor",), s)


def test_star_is_for_listed_actions_with_their_condition(documents):
    region = {"StringEquals": {"aws:RequestedRegion": "eu-north-1"}}
    added = add(documents, APPLY_PART, Action=["logs:DescribeLogGroups", "logs:DeleteLogGroup"], Resource="*", Condition=region)
    refused(documents, "with logs:DeleteLogGroup")
    added["Action"] = "logs:DescribeLogGroups"
    assert added_problems(documents) == []
    del added["Condition"]
    refused(documents, "without aws:RequestedRegion")


@pytest.mark.parametrize(("policy", "action", "table", "keys"), [
    (OPERATOR_PART, "dynamodb:PutItem", "rl-ds-locks", None),
    (OPERATOR_PART, "dynamodb:PutItem", "rl-ds-locks", ["bedrock-queue"]),
    (OPERATOR_PART, "dynamodb:UpdateItem", "rl-ds-budget", ["brief-16"]),
    (OPERATOR_PART, "dynamodb:BatchWriteItem", "rl-ds-locks", ["probe"]),
    (EVAL, "dynamodb:UpdateItem", "rl-ds-budget", ["brief-19"]),
    (APPLY_PART, "dynamodb:PutItem", "rl-ds-locks", ["bedrock-queue"]),
    (APPLY_PART, "dynamodb:DeleteTable", "rl-ds-locks", None),
])
def test_lease_and_budget_are_written_by_item(documents, policy, action, table, keys):
    condition = {"ForAnyValue:StringEquals": {"dynamodb:LeadingKeys": keys}} if keys else {}
    add(documents, policy, Action=action, Resource=TABLE + table, Condition=condition)
    refused(documents, "name their item in dynamodb:LeadingKeys")


def monitor(resource: str, action: str = "s3:GetObject", condition: dict = OWN) -> list[str]:
    s = {"Sid": "Added", "Effect": "Allow", "Action": action, "Resource": resource, "Condition": condition}
    return rules.statement_problems("rl-ds-fn-monitor", ("rl-ds-fn-monitor",), s)


@pytest.mark.parametrize("key", ["batches/*", "labels/*", "index.json"])
def test_the_monitor_reads_named_folders_of_a_drill_run(key):
    resource = f"{RUNS}/{rules.DRILL_RUN}{key}"
    assert monitor(resource) == []
    # What the pattern opens, with `*` and `?` as IAM reads them: both match a slash.
    pattern = re.compile(re.escape(resource).replace(r"\*", ".*").replace(r"\?", "."))
    run = f"{RUNS}/drill/dr-20270112T101500Z-1a2b3c4d/"
    assert pattern.fullmatch(run + key.replace("*", "b01.ndjson"))
    for other in ("result/", "result/batches/", "result/labels/", "x/"):
        assert not pattern.fullmatch(run + other + "index.json")
        assert not pattern.fullmatch(run + other + key.replace("*", "b01.ndjson"))


@pytest.mark.parametrize("key", [
    "drill/*/index.json", "drill/*/batches/*", "drill/*/labels/*", "drill/dr-*/index.json", rules.DRILL_RUN + "*",
    rules.DRILL_RUN + "result/*", rules.DRILL_RUN + "result/index.json", "monitor/*/index.json"])
def test_other_patterns_in_a_key_are_refused(key):
    assert monitor(f"{RUNS}/{key}")


def test_the_drill_form_is_for_one_role_and_one_bucket(documents):
    assert monitor(f"{RUNS.replace('runs', 'registry')}/{rules.DRILL_RUN}index.json")
    add(documents, OPERATOR_PART, Action="s3:GetObject", Resource=f"{RUNS}/{rules.DRILL_RUN}index.json", Condition=OWN)
    refused(documents, "a wildcard that is not the end of a prefix")


def test_metrics_go_to_one_namespace_from_two_roles(documents):
    namespace = {"StringEquals": {"cloudwatch:namespace": "RL/DS"}}
    assert monitor("*", "cloudwatch:PutMetricData", namespace) == []
    assert monitor("*", "cloudwatch:PutMetricData", {})
    assert monitor("*", "cloudwatch:PutMetricData", {"StringEquals": {"cloudwatch:namespace": "Other"}})
    add(documents, APPLY_PART, Action="cloudwatch:PutMetricData", Resource="*", Condition=namespace)
    refused(documents, "is only for")


def ec2(role: str, actions, resources, **equals) -> list[str]:
    s = {"Sid": "Added", "Effect": "Allow", "Action": actions, "Resource": resources}
    if equals:
        s["Condition"] = {"StringEquals": equals["equals"]}
    return rules.statement_problems(f"{role}-brief-20", (role,), s)


@pytest.mark.parametrize(("role", "actions", "resources", "condition"), [
    (PLAN, ["ec2:DescribeVpcs"], "*", {"aws:RequestedRegion": "eu-north-1"}),
    (PLAN, "ec2:DescribeVpcAttribute", rules.EC2_VPC, rules.RESOURCE_TAGS),
    (APPLY, "ec2:CreateVpc", rules.EC2_VPC, rules.REQUEST_TAGS),
    (APPLY, ["ec2:CreateSubnet", "ec2:CreateSecurityGroup"], [rules.EC2_SUBNET, rules.EC2_GROUP], rules.REQUEST_TAGS),
    (APPLY, "ec2:CreateSubnet", rules.EC2_VPC, rules.RESOURCE_TAGS),
    (APPLY, "ec2:CreateTags", [rules.EC2_VPC], rules.REQUEST_TAGS | {"ec2:CreateAction": ["CreateVpc"]}),
    (APPLY, "ec2:DeleteVpc", [rules.EC2_VPC], rules.RESOURCE_TAGS),
])
def test_ec2_of_the_sandbox_network_is_accepted(role, actions, resources, condition):
    assert ec2(role, actions, resources, equals=condition) == []


@pytest.mark.parametrize(("role", "actions", "resources", "condition"), [
    # no region, another role, a write on "*"
    (PLAN, "ec2:DescribeVpcs", "*", None),
    (EVAL, "ec2:DescribeVpcs", "*", {"aws:RequestedRegion": "eu-north-1"}),
    (APPLY, "ec2:DeleteVpc", "*", {"aws:RequestedRegion": "eu-north-1"}),
    # no tag, one tag, another value
    (APPLY, "ec2:DeleteVpc", rules.EC2_VPC, None),
    (APPLY, "ec2:DeleteVpc", rules.EC2_VPC, {"aws:ResourceTag/Repo": "project52"}),
    (APPLY, "ec2:DeleteVpc", rules.EC2_VPC, rules.RESOURCE_TAGS | {"aws:ResourceTag/ManagedBy": "16-base"}),
    # request tags say nothing about what is there already
    (APPLY, "ec2:DeleteVpc", rules.EC2_VPC, rules.REQUEST_TAGS),
    (APPLY, "ec2:CreateSubnet", rules.EC2_VPC, rules.REQUEST_TAGS),
    (APPLY, "ec2:CreateTags", rules.EC2_VPC, rules.REQUEST_TAGS),
    (APPLY, "ec2:CreateTags", rules.EC2_VPC, rules.RESOURCE_TAGS),
    # an action or a resource that was not approved, a role that only reads, an operator
    (APPLY, "ec2:RunInstances", rules.EC2_VPC, rules.RESOURCE_TAGS),
    (APPLY, "ec2:DeleteVpc", rules.EC2_ARN + "instance/*", rules.RESOURCE_TAGS),
    (PLAN, "ec2:DeleteVpc", rules.EC2_VPC, rules.RESOURCE_TAGS),
    (OPERATOR, "ec2:DeleteVpc", rules.EC2_VPC, rules.RESOURCE_TAGS),
])
def test_wider_ec2_is_refused(role, actions, resources, condition):
    assert ec2(role, actions, resources, **({"equals": condition} if condition else {}))


@pytest.mark.parametrize("change", [
    {"Action": ["ec2:DeleteVpc"]}, {"Sid": "Other"}, {"Condition": {}}, {"Resource": ["*"]},
])
def test_the_interfaces_of_the_sandbox_are_one_fixed_statement(change):
    name, statement = rules.SANDBOX_INTERFACES
    assert rules.statement_problems(name, (name,), statement) == []
    assert rules.statement_problems(name, (name,), {**statement, **change})
    assert rules.statement_problems("rl-ds-fn-analyst", ("rl-ds-fn-analyst",), statement)


@pytest.mark.parametrize(("role", "name", "accepted"), [
    (OPERATOR, "rl-ds-probe-b18", True),
    (APPLY, "rl-ds-probe-b18", False),
    (OPERATOR, "rl-ds-runs2", False),
    (OPERATOR, "rl-ds-probe-*", False),
    (OPERATOR, "other-probe-b18", False),
])
def test_a_probe_bucket_with_a_digit_is_for_the_operator(role, name, accepted):
    resource = f"arn:aws:s3:::{name}-{rules.ACCOUNT}-eu-north-1"
    s = {"Sid": "Added", "Effect": "Allow", "Action": "s3:DeleteBucket", "Resource": resource, "Condition": OWN}
    assert (rules.statement_problems(f"{role}-brief-18", (role,), s) == []) == accepted


@pytest.mark.parametrize(("role", "action", "accepted"), [
    ("rl-ds-ci-holdout", "s3:GetObject", True),
    ("rl-ds-fn-decide", "s3:GetObject", False),
    ("rl-ds-fn-decide", "s3:GetObjectVersion", False),
    (OPERATOR, "s3:GetObject", False),
    (OPERATOR, "s3:PutObject", True),
])
def test_one_role_reads_the_holdout(role, action, accepted):
    s = {"Sid": "Added", "Effect": "Allow", "Action": action, "Resource": rules.HOLDOUT_OBJECT + "labsim/x", "Condition": OWN}
    assert (rules.statement_problems(f"{role}-brief-18", (role,), s) == []) == accepted


@pytest.mark.parametrize("change", ["remove", "weaken"])
def test_the_sandbox_interfaces_need_their_deny(documents, change):
    statements = documents[0]["rl-ds-fn-sandbox"]["inline_policies"]["rl-ds-fn-sandbox"]["Statement"]
    deny = next(s for s in statements if s["Effect"] == "Deny")
    if change == "remove":
        statements.remove(deny)
    else:
        deny["NotAction"].append("ec2:CreateNetworkInterface")
    refused(documents, "without the Deny")


def test_sids_are_unique(documents):
    add(documents, OPERATOR_PART, **GOOD)
    add(documents, OPERATOR_PART, **GOOD)
    refused(documents, "a Sid of its own")


@pytest.mark.parametrize(("policy", "limit"), [(APPLY_PART, 6144), (EVAL, 10_240)])
def test_size_limits(documents, policy, limit):
    add(documents, policy, Action="dynamodb:GetItem", Resource=[f"{TABLE}rl-ds-t{n}" for n in range(limit // 50)])
    refused(documents, f"the limit is {limit}")


# --- trust -------------------------------------------------------------------------------------------


def test_every_role_of_the_interfaces_has_an_expected_trust():
    for name in rules.BRIEF_OF:
        if name != OPERATOR:
            assert rules.expected_trust(name)
    claims = rules.expected_trust("rl-ds-ci-release")[0]["Condition"]["StringEquals"]
    assert claims[rules.OIDC + "sub"] == rules.SUB + "environment:ds-release"
    assert claims[rules.OIDC + "job_workflow_ref"].endswith("/model-release.yml@refs/heads/main")


@pytest.mark.parametrize(("claim", "value"), [
    ("sub", "repo:pdobesh@354404008/project52@1509984513:*"),
    ("sub", "repo:pdobesh/project52:environment:ds"),
    ("sub", rules.SUB + "environment:other"),
    ("sub", rules.SUB + "pull_request"),
    ("sub", [rules.SUB + "environment:ds", rules.SUB + "pull_request"]),
    ("aud", "someone.else"),
    ("ref", "refs/heads/other"),
    ("job_workflow_ref", rules.WORKFLOWS + "terraform.yml@refs/heads/other"),
    ("job_workflow_ref", rules.WORKFLOWS + "evals-live.yml@refs/heads/main"),
    ("job_workflow_ref", None),
])
def test_github_trust_is_exact(documents, claim, value):
    claims = documents[0][APPLY]["trust_policy"]["Statement"][0]["Condition"]["StringEquals"]
    claims.pop(rules.OIDC + claim) if value is None else claims.update({rules.OIDC + claim: value})
    refused(documents, f"{APPLY} trust")


def test_github_trust_uses_stringequals_only(documents):
    condition = documents[0][PLAN]["trust_policy"]["Statement"][0]["Condition"]
    condition["StringLike"] = condition.pop("StringEquals")
    refused(documents, f"{PLAN} trust")


def test_a_pull_request_pins_the_workflow(documents):
    claims = documents[0][PLAN]["trust_policy"]["Statement"][0]["Condition"]["StringEquals"]
    assert claims.pop(rules.OIDC + "workflow") == "terraform"
    refused(documents, f"{PLAN} trust")


def test_no_service_assumes_a_role_of_a_workflow(documents):
    documents[0][EVAL]["trust_policy"]["Statement"].append(rules.expected_trust("rl-ds-fn-model")[0])
    refused(documents, f"{EVAL} trust")


@pytest.mark.parametrize("principal", [
    {"AWS": "*"}, {"AWS": []}, {"AWS": "arn:aws:iam::<ACCT>:root"}, {"AWS": "arn:aws:iam::<OTHER>:user/owner"},
    {"AWS": ["arn:aws:iam::<ACCT>:user/owner", "arn:aws:iam::<ACCT>:user/claude-ro"]}, {"Service": "lambda.amazonaws.com"}])
def test_the_operator_is_the_owner(documents, principal):
    documents[0][OPERATOR]["trust_policy"]["Statement"][0]["Principal"] = principal
    refused(documents, f"{OPERATOR} trust")


@pytest.mark.parametrize(("text", "confirmed"), [
    ("trust_confirmed: true\n", True), ("trust_confirmed: false\n", False), ("roles: {}\n", False),
    ("# trust_confirmed: true\n", False), ("trust_confirmed: true\ntrust_confirmed: false\n", False)])
def test_the_flag_of_the_claims(tmp_path, text, confirmed):
    path = tmp_path / "roles.yaml"
    path.write_text(text, encoding="utf-8")
    assert (rules.confirmation_problem(path) is None) == confirmed


# --- golden.py ---------------------------------------------------------------------------------------


def test_golden_reads_the_documents_from_the_test_output():
    message = 'Rendered roles: {"rl-ds-x": {"path": "/rl/ds/"}}'
    line = json.dumps({"type": "diagnostic", "diagnostic": {"severity": "error", "summary": "s", "detail": message}})
    other = json.dumps({"type": "diagnostic", "diagnostic": {"severity": "error", "summary": "s", "detail": "broken"}})
    files, others = golden.rendered(f"not json\n{line}\n{other}\n")
    assert files == {rules.GOLDEN / "rl-ds-x.json": {"path": "/rl/ds/"}}
    assert others == ["s: broken"]
    with pytest.raises(ValueError):
        golden.rendered(line.replace("rl-ds-x", "../../x"))
