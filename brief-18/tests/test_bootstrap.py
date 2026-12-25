"""The roles, the policy parts and the probe entries that Brief 18 hands to Brief 16.

    python tests/test_bootstrap.py --write     writes tests/golden/ again; read the diff before a commit

A golden file is the rendered policy with <ACCT> for the account. Whether Terraform renders the same, and the trust
policies, is tested in brief-16/bootstrap/.
"""

import copy
import json
import re
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
POLICIES = ROOT / "bootstrap" / "policies"
GOLDEN = ROOT / "tests" / "golden"
ACCOUNT, REGION = "<ACCT>", "eu-north-1"
VARIABLES = {
    "partition": "aws", "region": REGION, "account_id": ACCOUNT,
    "registry_bucket": f"rl-ds-registry-{ACCOUNT}-{REGION}",
    "runs_bucket": f"rl-ds-runs-{ACCOUNT}-{REGION}",
    "holdout_bucket": f"rl-ds-holdout-{ACCOUNT}-{REGION}",
}
ROLES = ("rl-ds-ci-holdout", "rl-ds-fn-decide", "rl-ds-fn-audit")
PLAN, APPLY, OPERATOR = (f"rl-ds-{r}.brief-18" for r in ("ci-plan", "ci-apply", "operator"))
PARTS = (PLAN, APPLY, OPERATOR)
# AWS has no resource type for these two.
STAR = {"logs:DescribeLogGroups", "ssm:DescribeParameters"}

HOLDOUT = f"arn:aws:s3:::rl-ds-holdout-{ACCOUNT}-{REGION}"
LABELS = f"{HOLDOUT}/labsim/triage-v1/labels.holdout.ndjson"
RUNS = f"arn:aws:s3:::rl-ds-runs-{ACCOUNT}-{REGION}"
PROBE = f"arn:aws:s3:::rl-ds-probe-b18-{ACCOUNT}-{REGION}"
MODE = f"arn:aws:ssm:{REGION}:{ACCOUNT}:parameter/rl/ds/cascade/mode"


def table(name):
    return f"arn:aws:dynamodb:{REGION}:{ACCOUNT}:table/{name}"


def function(name):
    return f"arn:aws:lambda:{REGION}:{ACCOUNT}:function:{name}"


def log(name):
    return f"arn:aws:logs:{REGION}:{ACCOUNT}:log-group:/aws/lambda/{name}:*"


# Every right of the roles that run, and of the owner's part: (action, resource).
RIGHTS = {
    "rl-ds-ci-holdout": {
        # HeadObject needs GetObject too.
        ("s3:GetObject", LABELS), ("s3:GetObjectVersion", LABELS),
        ("dynamodb:GetItem", table("rl-ds-holdout-reads")), ("dynamodb:PutItem", table("rl-ds-holdout-reads")),
        ("dynamodb:GetItem", table("rl-ds-registry")),
        ("s3:PutObject", f"{RUNS}/holdout-scores/*"),
    },
    "rl-ds-fn-decide": {
        # A repeated batch reads the record that is already there.
        ("s3:GetObject", f"{RUNS}/decisions/*"), ("s3:PutObject", f"{RUNS}/decisions/*"),
        ("dynamodb:PutItem", table("rl-ds-escalations")),
        ("ssm:GetParameter", MODE),
        ("logs:CreateLogStream", log("rl-ds-decide")), ("logs:PutLogEvents", log("rl-ds-decide")),
    },
    "rl-ds-fn-audit": {
        ("s3:ListBucket", RUNS), ("s3:GetObject", f"{RUNS}/decisions/*"),
        ("s3:GetObject", f"{RUNS}/audit/*"), ("s3:PutObject", f"{RUNS}/audit/*"),
        ("ssm:GetParameter", MODE), ("ssm:PutParameter", MODE),
        ("logs:CreateLogStream", log("rl-ds-audit")), ("logs:PutLogEvents", log("rl-ds-audit")),
    },
    OPERATOR: {
        ("s3:PutObject", LABELS),
        ("lambda:InvokeFunction", function("rl-ds-decide")),
        # ops/replay.py. The role of Brief 16 reads the whole bucket already; this names what the replay needs.
        ("s3:ListBucket", RUNS), ("s3:GetObject", f"{RUNS}/decisions/*"), ("s3:GetObject", f"{RUNS}/audit/*"),
        *((f"s3:{a}", PROBE) for a in ("CreateBucket", "PutBucketPolicy", "GetBucketPolicy", "DeleteBucketPolicy",
                                       "ListBucket", "ListBucketVersions", "DeleteBucket")),
        *((f"s3:{a}", f"{PROBE}/probe/object.txt") for a in ("PutObject", "GetObject", "DeleteObject",
                                                             "DeleteObjectVersion")),
    },
}


def as_list(value):
    return value if isinstance(value, list) else [value]


def render(name):
    """What templatefile() does with a template that has only ${name} placeholders."""
    source = (POLICIES / f"{name}.json.tftpl").read_text(encoding="utf-8")
    assert "%{" not in source
    return json.loads(re.sub(r"\$\{([^}]*)\}", lambda m: VARIABLES[m[1]], source))


def rights(policy):
    return {(a, r) for s in policy["Statement"] for a in as_list(s["Action"]) for r in as_list(s["Resource"])}


def text(policy):
    return json.dumps(policy, indent=2, sort_keys=True) + "\n"


def size(policy):
    """Characters without white space, with an account ID of 12 digits."""
    return len(re.sub(r"\s", "", json.dumps(policy)).replace(ACCOUNT, "0" * 12))


def findings(name, policy):
    """The rules for a policy, and the stricter ones for a part."""
    found, part = [], name in PARTS
    sids = [s.get("Sid") for s in policy["Statement"]]
    if None in sids or len(set(sids)) != len(sids):
        found.append("sid")
    if size(policy) > 6144:
        found.append("size")
    for s in policy["Statement"]:
        if s["Effect"] != "Allow" or {"NotAction", "NotResource", "Principal"} & set(s):
            found.append("form")
            continue
        actions, resources = as_list(s["Action"]), as_list(s["Resource"])
        equals = s.get("Condition", {}).get("StringEquals", {})
        if any(a.lower().startswith(("iam:", "sts:")) for a in actions):
            found.append("iam")
        if any("*" in a or "?" in a for a in actions):
            found.append("wildcard action")
        if any(re.search(r"rl-ds-[A-Za-z0-9_-]*[*?]", r) for r in resources):
            found.append("rl-ds-*")
        if "*" in resources and not (part and set(actions) <= STAR and equals.get("aws:RequestedRegion") == REGION):
            found.append("every resource")
        if any(a.startswith("s3:") for a in actions) and actions != ["s3:CreateBucket"] \
                and equals.get("s3:ResourceAccount") != ACCOUNT:
            found.append("account of the bucket")
        if "lambda:AddPermission" in actions and equals.get("lambda:Principal") != "events.amazonaws.com":
            found.append("caller")
    return found


def test_the_files_are_the_ones_the_plan_names():
    assert {p.name for p in POLICIES.iterdir()} == {f"{n}.json.tftpl" for n in ROLES + PARTS}


@pytest.mark.parametrize("name", ROLES + PARTS)
def test_golden(name):
    rendered = text(render(name))
    assert (GOLDEN / f"{name}.json").read_text(encoding="utf-8") == rendered
    assert "${" not in rendered and not re.search(r"\d{12}", rendered)


@pytest.mark.parametrize("name", ROLES + PARTS)
def test_rules(name):
    assert findings(name, render(name)) == []


@pytest.mark.parametrize("change, finding", [
    ({"Sid": "B18CreateProbeBucket"}, "sid"),
    ({"Effect": "Deny"}, "form"),
    ({"Action": "iam:PassRole"}, "iam"),
    ({"Action": "s3:Get*"}, "wildcard action"),
    ({"Resource": f"arn:aws:lambda:{REGION}:{ACCOUNT}:function:rl-ds-*"}, "rl-ds-*"),
    ({"Resource": "*"}, "every resource"),
    ({"Action": "s3:PutObject"}, "account of the bucket"),
    ({"Action": "lambda:AddPermission"}, "caller"),
    ({"Resource": ["x" * 6200]}, "size"),
])
def test_a_planted_fault_is_found(change, finding):
    policy = copy.deepcopy(render(OPERATOR))
    replay = next(s for s in policy["Statement"] if s["Sid"] == "B18Replay")
    replay.update(change)
    assert finding in findings(OPERATOR, policy)


@pytest.mark.parametrize("name", sorted(RIGHTS))
def test_the_rights_are_exactly_these(name):
    assert rights(render(name)) == RIGHTS[name]


def test_a_listing_of_the_runs_is_limited_to_two_prefixes():
    for name in ("rl-ds-fn-audit", OPERATOR):
        lists = [s for s in render(name)["Statement"] if s["Resource"] == RUNS]
        assert [s["Condition"]["StringLike"] for s in lists] == [{"s3:prefix": ["decisions/*", "audit/*"]}]


def test_only_one_policy_reads_the_sealed_labels():
    reads = {n for n in ROLES + PARTS for a, r in rights(render(n))
             if a.startswith("s3:GetObject") and r.startswith(HOLDOUT)}
    assert reads == {"rl-ds-ci-holdout"}


def test_no_part_of_terraform_touches_an_object_of_the_holdout_or_deletes_the_data():
    for name in (PLAN, APPLY):
        found = rights(render(name))
        assert not [r for _, r in found if r.startswith(f"{HOLDOUT}/")]
        assert not {"s3:DeleteBucket", "dynamodb:DeleteTable", "lambda:InvokeFunction"} & {a for a, _ in found}


def test_the_plan_part_only_reads():
    verbs = {a.split(":")[1] for a, _ in rights(render(PLAN))}
    assert all(re.match(r"Get|List|Describe", v) for v in verbs)
    # What the plan reads, the apply reads too.
    assert rights(render(PLAN)) <= rights(render(APPLY))


def test_the_apply_part_may_create_every_kind_of_the_stack():
    found = rights(render(APPLY))
    for action, resource in (
        ("s3:CreateBucket", HOLDOUT), ("s3:PutBucketPolicy", HOLDOUT), ("s3:PutBucketVersioning", HOLDOUT),
        ("dynamodb:CreateTable", table("rl-ds-holdout-reads")), ("dynamodb:CreateTable", table("rl-ds-escalations")),
        ("ssm:PutParameter", MODE),
        ("lambda:CreateFunction", function("rl-ds-decide")), ("lambda:CreateFunction", function("rl-ds-audit")),
        ("lambda:AddPermission", function("rl-ds-audit")),
        ("events:PutTargets", f"arn:aws:events:{REGION}:{ACCOUNT}:rule/rl-ds-audit"),
        ("cloudwatch:PutMetricAlarm", f"arn:aws:cloudwatch:{REGION}:{ACCOUNT}:alarm:rl-ds-decide-audit"),
        ("logs:CreateLogGroup", log("rl-ds-decide")),
    ):
        assert (action, resource) in found
    assert ("lambda:AddPermission", function("rl-ds-decide")) not in found


# roles.yaml

def test_roles():
    roles = yaml.safe_load((ROOT / "bootstrap" / "roles.yaml").read_text(encoding="utf-8"))["roles"]
    assert set(roles) == set(ROLES)
    assert all(set(r) == {"description", "trust"} and r["description"].startswith("Brief 18: ") for r in roles.values())
    assert roles["rl-ds-ci-holdout"]["trust"] == [
        {"github": {"environment": "ds-holdout", "workflow_file": "holdout-score.yml"}}]
    for name in ("rl-ds-fn-decide", "rl-ds-fn-audit"):
        assert roles[name]["trust"] == [{"service": "lambda.amazonaws.com"}]


# probe.yaml: the shape, not the tool. The owner lists the tests with probe_ds.py before a run.

def probe_tests():
    document = yaml.safe_load((ROOT / "probe.yaml").read_text(encoding="utf-8"))
    assert (document["version"], document["brief"]) == (1, "brief-18")
    return {t["id"]: t for t in document["tests"]}


def probe_rights(test):
    """The IAM rights that the calls need. delete_all_versions lists the versions and deletes each one."""
    needed = set()
    for step in test["steps"] + test["cleanup"]:
        call = "".join(word.capitalize() for word in step["operation"].split("_"))
        actions = {"DeleteAllVersions": ("ListBucketVersions", "DeleteObject", "DeleteObjectVersion")}.get(call, (call,))
        for action in actions:
            resource = f"{PROBE}/{step['parameters']['Key']}" if "Object" in action else PROBE
            needed.add((f"s3:{action}", resource))
    return needed


def test_probe_entries():
    tests = probe_tests()
    assert {(t["test"], t["runs_in"]) for t in tests.values() if "runs_in" in t} == {
        ("a3-4", "brief-16"), ("a3-6", "brief-16")}
    assert "manual" in tests["b18-oidc-claims-ds-holdout"]
    assert all("go" in t and "decides" in t for t in tests.values() if "runs_in" not in t)


def test_probe_of_the_bucket_policy():
    test = probe_tests()["b18-one-reader-bucket-policy"]
    assert (test["wave"], test["writes"], test["costs"]) == (2, True, True)
    buckets = {s["parameters"]["Bucket"] for s in test["steps"] + test["cleanup"]}
    assert buckets == {"rl-ds-probe-b18-${account_id}-" + REGION}
    assert [s["operation"] for s in test["cleanup"]] == ["delete_bucket_policy", "delete_all_versions", "delete_bucket"]
    policy_at = [s["operation"] for s in test["steps"]].index("put_bucket_policy")
    reads = [(i < policy_at, s.get("expect", "ok")) for i, s in enumerate(test["steps"])
             if s["operation"] == "get_object"]
    # The positive control comes before the policy, the refusal after it.
    assert reads == [(True, "ok"), (False, ["AccessDenied"])]
    statements = test["steps"][policy_at]["parameters"]["Policy"]["Statement"]
    assert [s["Effect"] for s in statements] == ["Deny"]


def test_the_operator_has_exactly_the_rights_of_the_probe():
    needed = probe_rights(probe_tests()["b18-one-reader-bucket-policy"])
    granted = {(a, r) for a, r in RIGHTS[OPERATOR] if r.startswith(PROBE)}
    # ListBucket turns a missing key into "not found" instead of "access denied".
    assert needed <= granted and granted - needed == {("s3:ListBucket", PROBE)}


if __name__ == "__main__":
    if sys.argv[1:] != ["--write"]:
        sys.exit(__doc__)
    GOLDEN.mkdir(parents=True, exist_ok=True)
    for policy_name in ROLES + PARTS:
        (GOLDEN / f"{policy_name}.json").write_text(text(render(policy_name)), encoding="utf-8", newline="\n")
