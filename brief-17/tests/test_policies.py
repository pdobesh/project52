"""Roles, policy templates and probe of Brief 17 (plan step 0). No AWS; account ID is <ACCT>."""

import json
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
POLICIES = ROOT / "bootstrap" / "policies"
AT = "eu-north-1:<ACCT>"
NEW_ROLES = ("ci-train", "ci-release", "fn-model", "fn-model-rollback", "fn-probe")
PARTS = ("ci-plan", "ci-apply", "operator")
NAMES = [f"rl-ds-{r}" for r in NEW_ROLES] + [f"rl-ds-{r}.brief-17" for r in PARTS]


def arn(kind, name):
    forms = {
        "fn": f"arn:aws:lambda:{AT}:function:{name}",
        "log": f"arn:aws:logs:{AT}:log-group:/aws/lambda/{name}",
        "alarm": f"arn:aws:cloudwatch:{AT}:alarm:{name}",
        "rule": f"arn:aws:events:{AT}:rule/{name}",
        "table": f"arn:aws:dynamodb:{AT}:table/{name}",
        "param": f"arn:aws:ssm:{AT}:parameter{name}",
        "s3": "arn:aws:s3:::" + name.replace("/", "-<ACCT>-eu-north-1/", 1),
    }
    return forms[kind]


MODEL = arn("fn", "rl-ds-model")
MODELS = [MODEL, MODEL + ":*"]
ROLLBACK = arn("fn", "rl-ds-model-rollback")
BOTH = MODELS + [ROLLBACK, ROLLBACK + ":*"]
ALARMS = [arn("alarm", f"rl-ds-model-{n}") for n in ("errors", "duration")]
RULE = [arn("rule", "rl-ds-model-rollback")]
SWITCH = [arn("param", "/rl/ds/model/enabled")]
TABLE = [arn("table", "rl-ds-registry")]
GROUPS = [arn("log", n) for n in ("rl-ds-model", "rl-ds-model-rollback")]
PROBE_FN = arn("fn", "rl-ds-probe-lambda")
PROBE_AL = arn("fn", "rl-ds-probe-alarm")
PROBE_LOGS = [arn("log", n) + ":*" for n in ("rl-ds-probe-lambda", "rl-ds-probe-alarm")]
PACKAGES = [arn("s3", "rl-ds-registry/packages/17-serve/*")]


UNNAMED = {"logs:DescribeLogGroups", "ssm:DescribeParameters"}


def rights(*rows):
    """Rows of (service, "Action Action", resources) as a set of (action, resource)."""
    return {(f"{service}:{a}", r) for service, actions, resources in rows for a in actions.split() for r in resources}


READS = [
    ("lambda", "GetFunction GetFunctionCodeSigningConfig GetFunctionConfiguration ListTags "
               "ListVersionsByFunction", BOTH),
    ("lambda", "GetPolicy", [ROLLBACK]),
    ("lambda", "GetAlias", [MODEL]),
    ("cloudwatch", "DescribeAlarms ListTagsForResource", ALARMS),
    ("events", "DescribeRule ListTagsForResource ListTargetsByRule", RULE),
    ("ssm", "GetParameter ListTagsForResource", SWITCH),
    ("logs", "ListTagsForResource", GROUPS),
]

# The table of plan step 0.
EXPECTED = {
    "rl-ds-ci-train": rights(
        ("s3", "PutObject", [arn("s3", "rl-ds-registry/snapshots/*"), arn("s3", "rl-ds-registry/models/triage-clf/*")]),
        ("s3", "GetObject", [arn("s3", "rl-ds-registry/models/triage-clf/*")]),
        ("dynamodb", "PutItem", TABLE),
    ),
    "rl-ds-ci-release": rights(
        ("s3", "GetObject", [arn("s3", "rl-ds-registry/models/triage-clf/*")]),
        ("s3", "PutObject", [arn("s3", "rl-ds-registry/releases/triage-clf/*"), arn("s3", "rl-ds-runs/labels/*"),
                             arn("s3", "rl-ds-runs/release-log/*")]),
        ("lambda", "PublishVersion UpdateFunctionCode GetAlias UpdateAlias", [MODEL]),
        ("lambda", "GetFunctionConfiguration InvokeFunction", MODELS),
        ("dynamodb", "GetItem PutItem", TABLE),
        ("cloudwatch", "DescribeAlarmHistory DescribeAlarms", ALARMS),
    ),
    "rl-ds-fn-model": rights(
        ("logs", "CreateLogStream PutLogEvents", [GROUPS[0] + ":*"]),
        ("s3", "PutObject", [arn("s3", "rl-ds-runs/inference-log/*")]),
        ("ssm", "GetParameter", SWITCH),
    ),
    "rl-ds-fn-model-rollback": rights(
        ("lambda", "GetAlias UpdateAlias", [MODEL]),
        ("dynamodb", "GetItem UpdateItem", TABLE),
        ("logs", "CreateLogStream PutLogEvents", [GROUPS[1] + ":*"]),
    ),
    "rl-ds-fn-probe": rights(("logs", "CreateLogGroup CreateLogStream PutLogEvents", PROBE_LOGS)),
    # No read of packages/: the base of Brief 16 denies rl-ds-ci-plan every object of the registry.
    "rl-ds-ci-plan.brief-17": rights(*READS),
    "rl-ds-ci-apply.brief-17": rights(
        *READS,
        ("s3", "GetObject PutObject", PACKAGES),
        ("lambda", "CreateFunction DeleteFunction TagResource UntagResource UpdateFunctionCode "
                   "UpdateFunctionConfiguration", [MODEL, ROLLBACK]),
        ("lambda", "PublishVersion CreateAlias DeleteAlias UpdateAlias", [MODEL]),
        ("lambda", "AddPermission RemovePermission", [ROLLBACK]),
        ("cloudwatch", "DeleteAlarms PutMetricAlarm TagResource UntagResource", ALARMS),
        ("events", "DeleteRule PutRule PutTargets RemoveTargets TagResource UntagResource", RULE),
        ("ssm", "AddTagsToResource DeleteParameter PutParameter RemoveTagsFromResource", SWITCH),
        ("logs", "CreateLogGroup DeleteLogGroup DeleteRetentionPolicy PutRetentionPolicy TagResource UntagResource",
         GROUPS + [g + ":*" for g in GROUPS]),
    ),
    "rl-ds-operator.brief-17": rights(
        ("lambda", "CreateFunction DeleteFunction", [PROBE_FN, PROBE_AL]),
        ("lambda", "CreateAlias PublishVersion PutFunctionConcurrency UpdateFunctionCode", [PROBE_FN]),
        ("lambda", "InvokeFunction", [PROBE_FN, PROBE_FN + ":*"]),
        ("lambda", "AddPermission", [PROBE_AL]),
        ("lambda", "GetFunctionConfiguration", [PROBE_FN, PROBE_AL]),
        ("cloudwatch", "DeleteAlarms DescribeAlarms PutMetricAlarm SetAlarmState", [arn("alarm", "rl-ds-probe-alarm")]),
        ("events", "DeleteRule DescribeRule PutRule PutTargets RemoveTargets", [arn("rule", "rl-ds-probe-alarm")]),
        ("logs", "DeleteLogGroup FilterLogEvents", PROBE_LOGS),
        ("s3", "DeleteObject DeleteObjectVersion PutObject", [arn("s3", "rl-ds-registry/probe/*")]),
        ("s3", "ListBucketVersions", ["arn:aws:s3:::rl-ds-registry-<ACCT>-eu-north-1"]),
        ("ssm", "PutParameter", SWITCH),
        # The switch drill (question 13).
        ("lambda", "InvokeFunction", [MODEL + ":live"]),
        # check_leftovers.py after the destroy of 17-serve.
        ("s3", "ListBucketVersions", ["arn:aws:s3:::rl-ds-runs-<ACCT>-eu-north-1"]),
        ("cloudwatch", "DescribeAlarms", ALARMS),
        ("logs", "DescribeLogGroups", ["*"]),
        ("ssm", "DescribeParameters", ["*"]),
    ),
}


def render(name):
    text = (POLICIES / f"{name}.json.tftpl").read_text(encoding="utf-8")
    text = text.replace("${account_id}", "<ACCT>").replace("${region}", "eu-north-1")
    assert "${" not in text, "unknown template variable"
    return json.loads(text)


def granted(policy):
    return {(a, r) for s in policy["Statement"] for a in s["Action"] for r in s["Resource"]}


def problems(name, policy):
    found = []
    for statement in policy["Statement"]:
        # AWS accepts no resource name for these two; the Region is the only limit.
        unnamed = (set(statement.get("Action", [])) <= UNNAMED and statement.get("Resource") == ["*"]
                   and statement.get("Condition") == {"StringEquals": {"aws:RequestedRegion": "eu-north-1"}})
        if statement.get("Effect") != "Allow" or "NotAction" in statement or "NotResource" in statement:
            found.append("only Allow with Action and Resource")
        if any(a.startswith(("iam:", "sts:")) or "*" in a or "?" in a for a in statement.get("Action", [])):
            found.append("forbidden action")
        if any(re.search(r"rl-ds-[A-Za-z0-9_-]*[*?]", r) or r == "*" or "rl-ds-holdout" in r
               for r in ([] if unnamed else statement.get("Resource", []))):
            found.append("forbidden resource")
    if len(json.dumps(policy, separators=(",", ":")).replace("<ACCT>", "0" * 12)) > 6144:
        found.append("over 6,144 characters")
    for statement in policy["Statement"]:
        equals = statement.get("Condition", {}).get("StringEquals", {})
        if any(a.startswith("s3:") for a in statement.get("Action", [])) and equals.get("s3:ResourceAccount") != "<ACCT>":
            found.append("s3 statement without s3:ResourceAccount")
        if "lambda:AddPermission" in statement.get("Action", []) and equals.get("lambda:Principal") != "events.amazonaws.com":
            found.append("AddPermission without lambda:Principal")
    if granted(policy) != EXPECTED[name]:
        found.append("rights differ from the table")
    return found


def test_one_template_per_role_and_part():
    assert sorted(p.name for p in POLICIES.iterdir()) == sorted(f"{n}.json.tftpl" for n in NAMES)
    assert sorted(EXPECTED) == sorted(NAMES)


@pytest.mark.parametrize("name", NAMES)
def test_policy(name):
    assert problems(name, render(name)) == []


@pytest.mark.parametrize("name", NAMES)
def test_no_account_id_in_template(name):
    assert not re.search(r"\d{12}", (POLICIES / f"{name}.json.tftpl").read_text(encoding="utf-8"))


@pytest.mark.parametrize("planted", [
    {"Effect": "Allow", "Action": ["s3:GetObject"], "Resource": [arn("s3", "rl-ds-registry/snapshots/*")]},
    {"Effect": "Deny", "Action": ["s3:PutObject"], "Resource": [arn("s3", "rl-ds-runs/labels/*")]},
    {"Effect": "Allow", "Action": ["iam:PassRole"], "Resource": [MODEL]},
    {"Effect": "Allow", "Action": ["lambda:GetAlias"], "Resource": [arn("fn", "rl-ds-*")]},
    {"Effect": "Allow", "Action": ["lambda:GetAlias"], "Resource": [MODEL + "x" * 6144]},
])
def test_a_planted_right_is_found(planted):
    policy = render("rl-ds-ci-train")
    policy["Statement"].append(planted)
    assert problems("rl-ds-ci-train", policy)


@pytest.mark.parametrize("name, sid_action", [("rl-ds-fn-model", "s3:PutObject"),
                                              ("rl-ds-operator.brief-17", "lambda:AddPermission")])
def test_a_missing_condition_is_found(name, sid_action):
    policy = render(name)
    for statement in policy["Statement"]:
        if sid_action in statement["Action"]:
            del statement["Condition"]
    assert any("without" in problem for problem in problems(name, policy))


@pytest.mark.parametrize("name", ["rl-ds-ci-train", "rl-ds-ci-release", "rl-ds-fn-model-rollback"])
def test_registry_items_of_one_model_only(name):
    for statement in render(name)["Statement"]:
        if statement["Action"][0].startswith("dynamodb:"):
            assert statement["Condition"] == {"ForAllValues:StringEquals": {"dynamodb:LeadingKeys": ["triage-clf"]}}


def load_yaml(name):
    import yaml

    return yaml.safe_load((ROOT / name).read_text(encoding="utf-8"))


def test_trust():
    roles = load_yaml("bootstrap/roles.yaml")["roles"]
    assert {name: role["trust"] for name, role in roles.items()} == {
        "rl-ds-ci-train": [{"github": {"ref": "refs/heads/main", "workflow_file": "model-release.yml"}}],
        "rl-ds-ci-release": [{"github": {"environment": "ds-release", "workflow_file": "model-release.yml"}}],
        **{f"rl-ds-fn-{n}": [{"service": "lambda.amazonaws.com"}] for n in ("model", "model-rollback", "probe")},
    }


def test_probe_functions_get_the_probe_role_only():
    calls = [step for test in load_yaml("probe.yaml")["tests"] for step in test.get("steps", [])]
    roles = [step["parameters"]["Role"] for step in calls if step["operation"] == "create_function"]
    assert roles and set(roles) == {"arn:aws:iam::${account_id}:role/rl/ds/rl-ds-fn-probe"}
