"""Roles and policies that Brief 19 hands in to the bootstrap of Brief 16. No AWS, no Terraform."""

import copy
import json
import re
from pathlib import Path

import pytest

BRIEF = Path(__file__).resolve().parents[1]
POLICIES = BRIEF / "bootstrap" / "policies"
LIMIT = 6144
VARIABLES = {
    "partition": "aws", "region": "eu-north-1", "account_id": "<ACCT>",
    **{f"{n}_bucket": f"rl-ds-{n}-<ACCT>-eu-north-1" for n in ("registry", "runs", "holdout")},
    "state_bucket": "tfstate-<ACCT>-eu-north-1",
}

MONITOR, DRILL = "rl-ds-fn-monitor.json.tftpl", "rl-ds-ci-drill.json.tftpl"
APPLY, PLAN = "rl-ds-ci-apply.brief-19.json.tftpl", "rl-ds-ci-plan.brief-19.json.tftpl"
OPERATOR = "rl-ds-operator.brief-19.json.tftpl"
NAMES = [MONITOR, DRILL, APPLY, PLAN, OPERATOR]

RUNS = "arn:aws:s3:::rl-ds-runs-<ACCT>-eu-north-1"
REG = "arn:aws:s3:::rl-ds-registry-<ACCT>-eu-north-1"
HERE = "eu-north-1:<ACCT>:"


def words(text):
    return set(text.split())


ACTIONS = {
    MONITOR: words("s3:GetObject s3:PutObject s3:ListBucket ssm:GetParameter cloudwatch:PutMetricData "
                   "logs:CreateLogStream logs:PutLogEvents"),
    DRILL: words("s3:PutObject s3:GetObject s3:ListBucket"),
    PLAN: words("""
        lambda:GetFunction lambda:GetFunctionConfiguration lambda:GetFunctionCodeSigningConfig
        lambda:GetFunctionEventInvokeConfig lambda:GetPolicy lambda:ListVersionsByFunction lambda:ListTags
        events:DescribeRule events:ListTargetsByRule events:ListTagsForResource
        cloudwatch:DescribeAlarms cloudwatch:ListTagsForResource
        logs:ListTagsForResource logs:DescribeLogGroups
        ssm:GetParameter ssm:GetParameters ssm:ListTagsForResource ssm:DescribeParameters"""),
    OPERATOR: words("""
        lambda:CreateFunction lambda:GetFunction lambda:GetFunctionConfiguration lambda:InvokeFunction
        lambda:DeleteFunction lambda:TagResource
        logs:DescribeLogStreams logs:GetLogEvents logs:FilterLogEvents logs:DeleteLogGroup
        events:PutRule events:DescribeRule events:DeleteRule events:TagResource
        cloudwatch:PutMetricAlarm cloudwatch:DescribeAlarms cloudwatch:DeleteAlarms cloudwatch:TagResource
        cloudwatch:PutMetricData cloudwatch:DescribeAlarmHistory
        s3:PutObject s3:GetObject s3:DeleteObject s3:DeleteObjectVersion s3:ListBucket s3:ListBucketVersions
        ssm:PutParameter ssm:GetParameter lambda:ListVersionsByFunction logs:DescribeLogGroups"""),
}
ACTIONS[APPLY] = ACTIONS[PLAN] | words("""
    lambda:CreateFunction lambda:UpdateFunctionCode lambda:UpdateFunctionConfiguration lambda:DeleteFunction
    lambda:PublishVersion lambda:PutFunctionEventInvokeConfig lambda:UpdateFunctionEventInvokeConfig
    lambda:DeleteFunctionEventInvokeConfig lambda:RemovePermission lambda:AddPermission lambda:TagResource
    lambda:UntagResource events:PutRule events:EnableRule events:DisableRule events:DeleteRule events:PutTargets
    events:RemoveTargets events:TagResource events:UntagResource cloudwatch:PutMetricAlarm
    cloudwatch:DeleteAlarms cloudwatch:TagResource cloudwatch:UntagResource logs:CreateLogGroup
    logs:PutRetentionPolicy logs:DeleteRetentionPolicy logs:DeleteLogGroup logs:TagResource logs:UntagResource
    ssm:PutParameter ssm:DeleteParameter ssm:AddTagsToResource ssm:RemoveTagsFromResource
    s3:GetObject s3:PutObject s3:ListBucket""")


def function(name):
    return f"arn:aws:lambda:{HERE}function:{name}"


def log_group(name):
    arn = f"arn:aws:logs:{HERE}log-group:/aws/lambda/{name}"
    return {arn, arn + ":*"}


ALARMS = {f"arn:aws:cloudwatch:{HERE}alarm:rl-ds-monitor-{n}"
          for n in ("data-drift", "prediction-drift", "accuracy", "heartbeat")}
RULE = f"arn:aws:events:{HERE}rule/rl-ds-monitor"
SWITCH = f"arn:aws:ssm:{HERE}parameter/rl/ds/monitor/enabled"
MONITOR_FUNCTION = {function("rl-ds-monitor"), function("rl-ds-monitor") + ":*"}
PLAN_RESOURCES = MONITOR_FUNCTION | ALARMS | log_group("rl-ds-monitor") | {RULE, SWITCH, "*"}

RESOURCES = {
    MONITOR: {f"{RUNS}/drill/dr-????????T??????Z-????????/batches/*", f"{RUNS}/drill/dr-????????T??????Z-????????/labels/*", f"{RUNS}/drill/dr-????????T??????Z-????????/index.json",
              f"{RUNS}/monitor/*", RUNS, SWITCH, "*", f"arn:aws:logs:{HERE}log-group:/aws/lambda/rl-ds-monitor:*"},
    DRILL: {f"{RUNS}/drill/*", f"{RUNS}/monitor/*", RUNS},
    PLAN: PLAN_RESOURCES,
    APPLY: PLAN_RESOURCES | {f"{REG}/packages/19-monitor/*", REG},
    OPERATOR: ALARMS | log_group("rl-ds-monitor") | log_group("rl-ds-probe-lambda") | {
        function("rl-ds-probe-lambda"), f"arn:aws:events:{HERE}rule/rl-ds-probe-monitor",
        f"arn:aws:lambda:{HERE}function:rl-ds-monitor", f"arn:aws:events:{HERE}rule/rl-ds-monitor",
        f"arn:aws:cloudwatch:{HERE}alarm:rl-ds-probe-monitor", "*", f"{REG}/probe/19-monitor/*",
        f"{RUNS}/drill/*", f"{RUNS}/monitor/*", RUNS, REG, SWITCH},
}


def as_list(value):
    return value if isinstance(value, list) else [value]


def render(text):
    unknown = set(re.findall(r"\$\{([^}]*)\}", text)) - set(VARIABLES)
    if unknown or "%{" in text:
        raise ValueError(f"unknown template variable or directive: {sorted(unknown)}")
    return json.loads(re.sub(r"\$\{([a-z_]+)\}", lambda m: VARIABLES[m[1]], text))


def load(name):
    return render((POLICIES / name).read_text(encoding="utf-8"))


def size(document):
    return len(re.sub(r"\s", "", json.dumps(document)).replace("<ACCT>", "0" * 12))


def actions(document):
    return {a for s in document["Statement"] for a in as_list(s["Action"])}


def resources(document):
    return {r for s in document["Statement"] for r in as_list(s["Resource"])}


def problems(document):
    found = []
    sids = [s.get("Sid") for s in document["Statement"]]
    if None in sids or len(set(sids)) != len(sids):
        found.append("every statement has its own Sid")
    for s in document["Statement"]:
        if s.get("Effect") != "Allow" or set(s) - {"Sid", "Effect", "Action", "Resource", "Condition"}:
            found.append("Allow with Action and Resource only")
        names = as_list(s["Action"])
        equals = s.get("Condition", {}).get("StringEquals", {})
        if any(a.lower().startswith(("iam:", "sts:")) for a in names):
            found.append("no IAM or STS action, so no PassRole")
        if any("*" in a or "?" in a for a in names):
            found.append("wildcard in an action")
        if any(re.search(r"rl-ds-[A-Za-z0-9_-]*[*?]", r) for r in as_list(s["Resource"])):
            found.append("rl-ds-* in a resource")
        if "cloudwatch:PutMetricData" in names and equals.get("cloudwatch:namespace") != "RL/DS":
            found.append("PutMetricData without the namespace")
        if "lambda:AddPermission" in names and equals.get("lambda:Principal") != "events.amazonaws.com":
            found.append("AddPermission without the principal")
        if any(a.startswith("s3:") for a in names) and equals.get("s3:ResourceAccount") != "<ACCT>":
            found.append("S3 without s3:ResourceAccount")
        if "*" in as_list(s["Resource"]) and equals.get("aws:RequestedRegion") != "eu-north-1":
            found.append("resource * without the Region")
    if size(document) > LIMIT:
        found.append("too long")
    return found


def test_the_folder_holds_these_templates_only():
    assert sorted(p.name for p in POLICIES.glob("*")) == sorted(NAMES)


@pytest.mark.parametrize("name", NAMES)
def test_policy_is_as_the_tables_say(name):
    document = load(name)
    assert problems(document) == []
    assert actions(document) == ACTIONS[name]
    assert resources(document) == RESOURCES[name]
    assert b"\r" not in (POLICIES / name).read_bytes()


def prefixes(name, bucket):
    return [s["Condition"]["StringLike"]["s3:prefix"] for s in load(name)["Statement"]
            if "s3:ListBucket" in as_list(s["Action"]) and s["Resource"] == bucket]


def test_list_prefixes():
    assert prefixes(MONITOR, RUNS) == [["drill/*", "monitor/*"]]
    assert prefixes(DRILL, RUNS) == [["monitor/*"]]
    assert prefixes(APPLY, REG) == [["packages/19-monitor/*"]]
    assert prefixes(OPERATOR, RUNS) == [["drill/*", "monitor/*"]]
    assert prefixes(OPERATOR, REG) == [["probe/19-monitor/*", "packages/19-monitor/*"]]


def allowed(name, action):
    return {r for s in load(name)["Statement"] if action in as_list(s["Action"]) for r in as_list(s["Resource"])}


def test_the_roles_are_separated():
    assert allowed(MONITOR, "s3:GetObject") == {
        f"{RUNS}/drill/dr-????????T??????Z-????????/batches/*", f"{RUNS}/drill/dr-????????T??????Z-????????/labels/*", f"{RUNS}/drill/dr-????????T??????Z-????????/index.json",
        f"{RUNS}/monitor/*"}
    assert allowed(MONITOR, "s3:PutObject") == {f"{RUNS}/monitor/*"}
    assert allowed(DRILL, "s3:PutObject") == {f"{RUNS}/drill/*"}
    assert allowed(DRILL, "s3:GetObject") == {f"{RUNS}/monitor/*"}
    assert not any(a.startswith("cloudwatch:") for a in actions(load(DRILL)))
    verbs = {a.split(":")[1] for a in actions(load(PLAN))}
    assert all(v.startswith(("Get", "List", "Describe")) for v in verbs)


def test_add_permission_names_the_rule_service():
    statement, = [s for s in load(APPLY)["Statement"] if s["Action"] == "lambda:AddPermission"]
    assert statement["Condition"] == {"StringEquals": {"lambda:Principal": "events.amazonaws.com"}}


@pytest.mark.parametrize("change", [
    {"Effect": "Deny"},
    {"Action": "iam:PassRole"},
    {"Action": "s3:*"},
    {"Resource": "arn:aws:lambda:eu-north-1:<ACCT>:function:rl-ds-*"},
    {"Action": "cloudwatch:PutMetricData", "Condition": {}},
    {"Action": "lambda:AddPermission", "Condition": {}},
    {"Action": "s3:GetObject", "Condition": {}},
    {"Resource": "*", "Condition": {}},
    {"Resource": [f"{RUNS}/{'x' * 200}{n}" for n in range(40)]},
])
def test_a_planted_fault_is_found(change):
    document = copy.deepcopy(load(APPLY))
    document["Statement"][0].update(change)
    assert problems(document)


def test_an_added_action_is_not_in_the_table():
    document = load(DRILL)
    document["Statement"][0]["Action"] = ["s3:PutObject", "s3:DeleteObject"]
    assert actions(document) != ACTIONS[DRILL]


def test_an_unknown_template_variable_fails():
    with pytest.raises(ValueError):
        render('{"a": "${bucket}"}')


# Trust

def roles():
    text = (BRIEF / "bootstrap" / "roles.yaml").read_text(encoding="utf-8")
    return json.loads("\n".join(x for x in text.splitlines() if not x.startswith("#")))["roles"]


TRUST = {
    "rl-ds-fn-monitor": [{"service": "lambda.amazonaws.com"}],
    "rl-ds-ci-drill": [{"github": {"ref": "refs/heads/main", "workflow_file": "drift-drills.yml"}}],
}


def test_trust():
    assert {name: role["trust"] for name, role in roles().items()} == TRUST
    assert all(role["description"].startswith("Brief 19:") for role in roles().values())
