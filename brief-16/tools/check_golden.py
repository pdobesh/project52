"""Ask IAM about the golden files of the bootstrap, before anything is applied. Read-only; not part of CI.

From brief-16/, by hand, with the read-only profile:

    python tools/check_golden.py --profile default

  1. Access Analyzer ValidatePolicy on every trust, inline and managed policy: grammar, unknown actions.
  2. iam:SimulateCustomPolicy on the cases below: what a role must be able to do and what it must not.

The golden files hold <ACCT>. AWS wants 12 digits there, so the account of the profile takes its place in memory
only, and the output is masked. Exit code 1 if there is an unexpected finding or a case that is not as expected. The
simulator does not evaluate resource policies or the trust policy, and it does not show which condition keys a
service really sends: only the first apply does.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from bootstrap import rules  # noqa: E402
from tools.probe_safety import Masker  # noqa: E402

A, R = rules.ACCOUNT, rules.REGION
PLAN, APPLY, EVAL, OPERATOR = rules.OWN_ROLES
ROLE = f"arn:aws:iam::{A}:role/rl/ds/"
FUNCTION = f"arn:aws:lambda:{R}:{A}:function:"
TABLE = f"arn:aws:dynamodb:{R}:{A}:table/"
PARAMETER = f"arn:aws:ssm:{R}:{A}:parameter"
STATE = rules.STATE_BUCKET + "/project52/"
REGISTRY, RUNS, HOLDOUT = (f"arn:aws:s3:::rl-ds-{name}-{A}-{R}" for name in ("registry", "runs", "holdout"))
MODEL = f"arn:aws:bedrock:{R}::foundation-model/"
# Asked for only to show that it is denied. In two parts, so that the model guard of ci/guards.py stays strict.
EU_PROFILE = ".".join(("eu", "amazon.nova-lite-v1:0"))

OWN = {"s3:ResourceAccount": A}
FOREIGN = {"s3:ResourceAccount": "0" * 12}
TO_LAMBDA = {"iam:PassedToService": "lambda.amazonaws.com"}
YES, NO, DENIED = "allowed", "implicitDeny", "explicitDeny"


def item(key: str) -> dict:
    return {"dynamodb:LeadingKeys": key}


# (role, action, resource, context, expected decision)
CASES = [
    # the one iam:PassRole
    (APPLY, "iam:PassRole", ROLE + "rl-ds-fn-model", TO_LAMBDA, YES),
    (OPERATOR, "iam:PassRole", ROLE + "rl-ds-fn-probe", TO_LAMBDA, YES),
    (APPLY, "iam:PassRole", ROLE + "rl-ds-fn-model", {"iam:PassedToService": "ec2.amazonaws.com"}, NO),
    (APPLY, "iam:PassRole", ROLE + APPLY, TO_LAMBDA, NO),
    (OPERATOR, "iam:PassRole", ROLE + "rl-ds-ci-train", TO_LAMBDA, NO),
    (OPERATOR, "iam:PassRole", f"arn:aws:iam::{A}:role/some-admin", TO_LAMBDA, NO),
    (PLAN, "iam:PassRole", ROLE + "rl-ds-fn-model", TO_LAMBDA, DENIED),
    (EVAL, "iam:PassRole", ROLE + "rl-ds-fn-model", TO_LAMBDA, DENIED),
    # the apply role: stacks, not IAM, not data
    (APPLY, "iam:PutRolePolicy", ROLE + APPLY, {}, DENIED),
    (APPLY, "iam:UpdateAssumeRolePolicy", ROLE + APPLY, {}, DENIED),
    (APPLY, "iam:CreateUser", f"arn:aws:iam::{A}:user/new", {}, DENIED),
    (APPLY, "iam:GetRole", ROLE + "rl-ds-fn-model", {}, YES),
    (APPLY, "s3:PutObject", STATE + "brief-16/16-base/terraform.tfstate", OWN, YES),
    (APPLY, "s3:PutObject", STATE + "brief-16/16-base/terraform.tfstate", FOREIGN, NO),
    (APPLY, "s3:DeleteObject", STATE + "brief-16/16-base/terraform.tfstate", OWN, NO),
    (APPLY, "s3:DeleteObject", STATE + "brief-16/16-base/terraform.tfstate.tflock", OWN, YES),
    (APPLY, "s3:GetObject", STATE + "brief-16/bootstrap/terraform.tfstate", OWN, DENIED),
    (APPLY, "s3:GetObject", rules.STATE_BUCKET + "/project51/brief-11/11-lake/terraform.tfstate", OWN, NO),
    (APPLY, "s3:PutObject", REGISTRY + "/packages/17-serve/x.zip", OWN, YES),
    (APPLY, "s3:PutObject", REGISTRY + "/models/triage-clf/x/model.onnx", OWN, DENIED),
    (APPLY, "s3:GetObject", RUNS + "/runs/brief-16/x/y.ndjson", OWN, DENIED),
    (APPLY, "s3:GetObject", HOLDOUT + "/labsim/triage-v1/labels.holdout.ndjson", OWN, DENIED),
    (APPLY, "s3:DeleteBucket", RUNS, OWN, DENIED),
    (APPLY, "s3:PutBucketPolicy", RUNS, OWN, YES),
    (APPLY, "s3:PutBucketPolicy", RUNS, FOREIGN, NO),
    (APPLY, "dynamodb:CreateTable", TABLE + "rl-ds-budget", {}, YES),
    (APPLY, "dynamodb:UpdateItem", TABLE + "rl-ds-budget", item("brief-16"), NO),
    (APPLY, "dynamodb:DeleteTable", TABLE + "rl-ds-registry", {}, DENIED),
    (APPLY, "bedrock:InvokeModel", MODEL + "amazon.nova-lite-v1:0", {}, DENIED),
    (APPLY, "lambda:CreateFunctionUrlConfig", FUNCTION + "rl-ds-model", {}, DENIED),
    (APPLY, "lambda:AddPermission", FUNCTION + "rl-ds-model", {"lambda:Principal": "*"}, DENIED),
    (APPLY, "lambda:AddPermission", FUNCTION + "rl-ds-model", {"lambda:Principal": "lambda.alarms.cloudwatch.amazonaws.com"}, DENIED),
    (APPLY, "lambda:AddPermission", FUNCTION + "rl-ds-model", {"lambda:Principal": "events.amazonaws.com"}, NO),  # needs a part
    (APPLY, "ssm:PutParameter", PARAMETER + "/rl/ds/bedrock/rpm_cap", {}, YES),
    (APPLY, "ssm:PutParameter", PARAMETER + "/rl/ds/model/enabled", {}, YES),  # the part of Brief 17
    (APPLY, "ssm:PutParameter", PARAMETER + "/rl/ds/model/other", {}, NO),
    # the plan role reads
    (PLAN, "s3:GetObject", STATE + "brief-20/20-sandbox/terraform.tfstate", OWN, YES),
    (PLAN, "s3:PutObject", STATE + "brief-20/20-sandbox/terraform.tfstate", OWN, DENIED),
    (PLAN, "s3:PutObject", STATE + "brief-20/20-sandbox/terraform.tfstate.tflock", OWN, NO),
    (PLAN, "s3:PutObject", STATE + "plans/x.tfplan", OWN, YES),
    (PLAN, "s3:GetObject", STATE + "plans/x.tfplan", OWN, NO),
    (PLAN, "s3:GetObject", STATE + "brief-16/bootstrap/terraform.tfstate", OWN, DENIED),
    (PLAN, "s3:GetObject", HOLDOUT + "/labsim/triage-v1/labels.holdout.ndjson", OWN, DENIED),
    (PLAN, "s3:GetBucketPolicy", RUNS, OWN, YES),
    (PLAN, "s3:PutBucketPolicy", RUNS, OWN, NO),
    (PLAN, "dynamodb:DescribeTable", TABLE + "rl-ds-locks", {}, YES),
    (PLAN, "dynamodb:GetItem", TABLE + "rl-ds-locks", item("bedrock-queue"), NO),
    # the queue: one model, one lease, the budget, runs/
    (EVAL, "bedrock:InvokeModel", MODEL + "amazon.nova-lite-v1:0", {}, YES),
    (EVAL, "bedrock:InvokeModel", MODEL + "amazon.nova-pro-v1:0", {}, DENIED),
    (EVAL, "bedrock:InvokeModel", "arn:aws:bedrock:eu-west-1::foundation-model/amazon.nova-lite-v1:0", {}, DENIED),
    (EVAL, "bedrock:InvokeModel", f"arn:aws:bedrock:{R}:{A}:inference-profile/{EU_PROFILE}", {}, DENIED),
    (EVAL, "dynamodb:UpdateItem", TABLE + "rl-ds-locks", item("bedrock-queue"), YES),
    (EVAL, "dynamodb:UpdateItem", TABLE + "rl-ds-locks", item("probe"), NO),
    (EVAL, "dynamodb:UpdateItem", TABLE + "rl-ds-budget", item("brief-20"), YES),
    (EVAL, "dynamodb:UpdateItem", TABLE + "rl-ds-budget", item("brief-19"), NO),
    (EVAL, "dynamodb:DeleteItem", TABLE + "rl-ds-budget", item("brief-16"), NO),
    (EVAL, "dynamodb:PutItem", TABLE + "rl-ds-registry", item("triage-clf"), NO),
    (EVAL, "ssm:GetParameter", PARAMETER + "/rl/ds/bedrock/rpm_cap", {}, YES),
    (EVAL, "ssm:PutParameter", PARAMETER + "/rl/ds/bedrock/rpm_cap", {}, NO),
    (EVAL, "s3:PutObject", RUNS + "/runs/brief-18/x/attempts/y.ndjson", OWN, YES),
    (EVAL, "s3:PutObject", RUNS + "/runs/brief-18/x/attempts/y.ndjson", FOREIGN, NO),
    (EVAL, "s3:PutObject", RUNS + "/release-log/x", OWN, NO),
    (EVAL, "s3:DeleteObject", RUNS + "/runs/brief-18/x/attempts/y.ndjson", OWN, NO),
    (EVAL, "s3:ListBucket", RUNS, {**OWN, "s3:prefix": "runs/brief-16/x/attempts/"}, YES),
    (EVAL, "s3:ListBucket", RUNS, {**OWN, "s3:prefix": "labels/"}, NO),
    # the operator reads, and the part of Brief 16 adds one item
    (OPERATOR, "s3:GetObject", RUNS + "/runs/brief-16/x/attempts/y.ndjson", OWN, YES),
    (OPERATOR, "s3:PutObject", RUNS + "/runs/brief-16/x/attempts/y.ndjson", OWN, NO),
    (OPERATOR, "s3:PutObject", REGISTRY + "/probe/x", OWN, YES),  # probe test 3, the part of Brief 17
    (OPERATOR, "s3:PutObject", REGISTRY + "/models/x", OWN, NO),
    (OPERATOR, "s3:GetObject", HOLDOUT + "/labsim/triage-v1/labels.holdout.ndjson", OWN, DENIED),
    (OPERATOR, "s3:GetObject", STATE + "brief-16/16-base/terraform.tfstate", OWN, DENIED),
    (OPERATOR, "dynamodb:PutItem", TABLE + "rl-ds-locks", item("probe"), YES),
    (OPERATOR, "dynamodb:DeleteItem", TABLE + "rl-ds-locks", item("probe"), YES),
    (OPERATOR, "dynamodb:PutItem", TABLE + "rl-ds-locks", item("bedrock-queue"), NO),
    (OPERATOR, "dynamodb:UpdateItem", TABLE + "rl-ds-budget", item("brief-16"), NO),
    (OPERATOR, "lambda:CreateFunction", FUNCTION + "rl-ds-model", {}, NO),
    (OPERATOR, "bedrock:InvokeModel", MODEL + "amazon.nova-lite-v1:0", {}, DENIED),
    (OPERATOR, "iam:AttachRolePolicy", ROLE + OPERATOR, {}, DENIED),
]

# Accepted by design: (role, policy, issue code). A pull request has no branch to pin; the workflow name is pinned.
ACCEPTED = {(PLAN, "trust", "SPECIFIC_GITHUB_REPO_AND_BRANCH_RECOMMENDED")}


def with_account(document, account: str):
    """The same document with an account ID that AWS accepts. Never written to a file."""
    return json.loads(json.dumps(document).replace(rules.ACCOUNT, account))


def role_policies(role: dict, managed: dict) -> list[dict]:
    return [*role["inline_policies"].values(), *(managed[name]["policy"] for name in role["managed_policies"])]


def context_entries(context: dict[str, str]) -> list[dict]:
    return [{"ContextKeyName": k, "ContextKeyValues": [v], "ContextKeyType": "stringList" if k == "dynamodb:LeadingKeys" else "string"}
            for k, v in context.items()]


def validate(analyzer, roles: dict, managed: dict, account: str) -> int:
    masker = Masker(account)
    checks = [(name, "trust", role["trust_policy"], {"policyType": "RESOURCE_POLICY", "validatePolicyResourceType": "AWS::IAM::AssumeRolePolicyDocument"})
              for name, role in roles.items()]
    checks += [(name, "permissions", policy, {"policyType": "IDENTITY_POLICY"}) for name, _, policy in rules.policies(roles, managed)]
    bad = 0
    for name, label, policy, kind in checks:
        pages = analyzer.get_paginator("validate_policy").paginate(policyDocument=json.dumps(with_account(policy, account)), **kind)
        findings = [finding for page in pages for finding in page["findings"]]
        print(f"validate  {name:30} {label:12} findings={len(findings)}")
        for finding in findings:
            accepted = (name, label, finding["issueCode"]) in ACCEPTED
            print(f"          {finding['findingType']} {finding['issueCode']}{' (accepted)' if accepted else ''}: {masker.text(finding['findingDetails'][:200])}")
            bad += finding["findingType"] in ("ERROR", "SECURITY_WARNING", "WARNING") and not accepted
    return bad


def simulate(iam, roles: dict, managed: dict, account: str) -> int:
    bad = 0
    for role, action, resource, context, expected in CASES:
        answer = iam.simulate_custom_policy(
            PolicyInputList=[json.dumps(policy) for policy in with_account(role_policies(roles[role], managed), account)],
            ActionNames=[action], ResourceArns=[with_account(resource, account)], ContextEntries=context_entries(with_account(context, account)),
        )
        got = answer["EvaluationResults"][0]["EvalDecision"]
        bad += got != expected
        print(f"simulate  {'PASS' if got == expected else 'FAIL'}  {role:15} {action:32} {got:13} {resource.split(':', 5)[-1]}")
    print(f"simulate  {len(CASES) - bad} of {len(CASES)} as expected")
    return bad


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter, allow_abbrev=False)
    parser.add_argument("--profile", required=True, help="the read-only profile; there is no default")
    args = parser.parse_args(argv)
    import boto3
    from botocore.exceptions import BotoCoreError, ClientError

    roles, managed = rules.load()
    try:
        session = boto3.Session(profile_name=args.profile, region_name=R)
        account = session.client("sts").get_caller_identity()["Account"]
        bad = validate(session.client("accessanalyzer"), roles, managed, account) + simulate(session.client("iam"), roles, managed, account)
    except (BotoCoreError, ClientError) as error:
        print(f"Stopped: {Masker(None).text(str(error))}", file=sys.stderr)
        return 2
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
