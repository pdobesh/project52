"""What must never be in the bootstrap. Reads the golden files and the templates only: no AWS, no Terraform.

`terraform test` compares the golden files with what Terraform renders; these rules say which golden files are
acceptable. tests/test_bootstrap_rules.py runs them in CI, and the owner's apply tool runs them before a plan.
Every function returns a list of problems. An empty list is a pass.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
GOLDEN = HERE / "tests" / "golden"
REPOSITORY = HERE.parent.parent
BRIEFS = ("16", "17", "18", "19", "20")

ACCOUNT, REGION = "<ACCT>", "eu-north-1"
INLINE_LIMIT, MANAGED_LIMIT, TRUST_LIMIT = 10_240, 6_144, 2_048  # characters, white space not counted

PLAN, APPLY, EVAL, OPERATOR = "rl-ds-ci-plan", "rl-ds-ci-apply", "rl-ds-ci-eval", "rl-ds-operator"
OWN_ROLES = (PLAN, APPLY, EVAL, OPERATOR)
PASS_ROLE = "rl-ds-pass-role"
LONG_SESSION = {EVAL: 21_600}  # every other role: 3600

# ds-interfaces-v1.md, section 3: role => (brief, workflow file, subjects).
MAIN = "ref:refs/heads/main"
CI_ROLES = {
    PLAN: ("16", "terraform.yml", ("pull_request", MAIN)),
    APPLY: ("16", "terraform.yml", ("environment:ds",)),
    EVAL: ("16", "evals-live.yml", (MAIN,)),
    "rl-ds-ci-train": ("17", "model-release.yml", (MAIN,)),
    "rl-ds-ci-release": ("17", "model-release.yml", ("environment:ds-release",)),
    "rl-ds-ci-holdout": ("18", "holdout-score.yml", ("environment:ds-holdout",)),
    "rl-ds-ci-drill": ("19", "drift-drills.yml", (MAIN,)),
    "rl-ds-ci-sandbox": ("20", "sandbox-drills.yml", (MAIN,)),
}
FUNCTION_ROLES = {
    "rl-ds-fn-model": "17", "rl-ds-fn-model-rollback": "17", "rl-ds-fn-probe": "17",
    "rl-ds-fn-decide": "18", "rl-ds-fn-audit": "18", "rl-ds-fn-monitor": "19",
    "rl-ds-fn-sandbox": "20", "rl-ds-fn-analyst": "20",
}
BRIEF_OF = {**{role: entry[0] for role, entry in CI_ROLES.items()}, **FUNCTION_ROLES, OPERATOR: "16"}

OIDC = "token.actions.githubusercontent.com:"
SUB = "repo:pdobesh@354404008/project52@1509984513:"
WORKFLOWS = "pdobesh/project52/.github/workflows/"
PULL_REQUEST_WORKFLOW = "terraform"  # the `name:` in terraform.yml

# AWS has no resource type for these actions. Each needs the condition beside it.
STAR_ACTIONS = {
    "logs:DescribeLogGroups": ("aws:RequestedRegion", REGION),
    "ssm:DescribeParameters": ("aws:RequestedRegion", REGION),
    "cloudwatch:PutMetricData": ("cloudwatch:namespace", "RL/DS"),
}
# Metrics are written by the monitor of Brief 19 and by the owner's probe. Another role needs a line here.
STAR_HOLDERS = {"cloudwatch:PutMetricData": {"rl-ds-fn-monitor", OPERATOR}}

# EC2 of the sandbox network (Brief 20), approved by the owner on 2026-12-25. EC2 gives a VPC, a subnet and a
# security group an ID that no name can be written for, so the two tags of the stack stand in for the name.
EC2_READS = ("ec2:DescribeNetworkAcls", "ec2:DescribeNetworkInterfaces", "ec2:DescribeRouteTables",
             "ec2:DescribeSecurityGroupRules", "ec2:DescribeSecurityGroups", "ec2:DescribeSubnets", "ec2:DescribeVpcs")
STAR_ACTIONS |= {action: ("aws:RequestedRegion", REGION) for action in EC2_READS}
STAR_HOLDERS |= {action: {PLAN, APPLY} for action in EC2_READS}
EC2_ARN = f"arn:aws:ec2:{REGION}:{ACCOUNT}:"
EC2_VPC, EC2_SUBNET, EC2_GROUP = (f"{EC2_ARN}{kind}/*" for kind in ("vpc", "subnet", "security-group"))
STACK_TAGS = {"ManagedBy": "20-sandbox", "Repo": "project52"}
REQUEST_TAGS = {f"aws:RequestTag/{key}": value for key, value in STACK_TAGS.items()}
RESOURCE_TAGS = {f"aws:ResourceTag/{key}": value for key, value in STACK_TAGS.items()}
EC2_CREATES = {"CreateSecurityGroup", "CreateSubnet", "CreateVpc"}
# What may be done to a resource that carries both tags. CreateSubnet and CreateSecurityGroup are here for the
# VPC they are made in: under request tags alone they would reach into any VPC of the account.
EC2_ON_TAGGED = {"ec2:CreateSecurityGroup", "ec2:CreateSubnet", "ec2:DeleteSecurityGroup", "ec2:DeleteSubnet", "ec2:DeleteVpc",
                 "ec2:DescribeVpcAttribute", "ec2:GetSecurityGroupsForVpc", "ec2:ModifyVpcAttribute", "ec2:RevokeSecurityGroupEgress"}
# A function in a VPC: Lambda asks for these on "*" (its documentation, "Required IAM permissions"). The whole
# statement is fixed; a Deny of the same policy keeps the code of the sandbox from using it.
SANDBOX_INTERFACES = ("rl-ds-fn-sandbox", {
    "Sid": "NetworkInterfaces", "Effect": "Allow", "Resource": "*",
    "Action": ["ec2:AssignPrivateIpAddresses", "ec2:CreateNetworkInterface", "ec2:DeleteNetworkInterface",
               "ec2:DescribeNetworkInterfaces", "ec2:DescribeSubnets", "ec2:UnassignPrivateIpAddresses"],
})
# The only caller of a function that a policy may allow: an EventBridge rule (reference-ds-stack.md, section A5).
FUNCTION_CALLER = "events.amazonaws.com"
NOVA_LITE = f"arn:aws:bedrock:{REGION}::foundation-model/amazon.nova-lite-v1:0"
FUNCTION_ROLE_PATTERN = f"arn:aws:iam::{ACCOUNT}:role/rl/ds/rl-ds-fn-*"
STATE_BUCKET = f"arn:aws:s3:::tfstate-{ACCOUNT}-{REGION}"

# The items of the two shared tables: (role, table) => key values. Nobody else writes there.
SHARED_ITEMS = {
    (EVAL, "rl-ds-locks"): {"bedrock-queue"},
    (EVAL, "rl-ds-budget"): {"brief-16", "brief-17", "brief-18", "brief-20"},
    (OPERATOR, "rl-ds-locks"): {"probe"},
}
# With one item per request, ForAnyValue on dynamodb:LeadingKeys is exact, and it is false without a key.
ONE_ITEM = {"dynamodb:GetItem", "dynamodb:PutItem", "dynamodb:UpdateItem", "dynamodb:DeleteItem"}
TABLE_READS = {"dynamodb:GetItem", "dynamodb:Query", "dynamodb:DescribeTable", "dynamodb:DescribeContinuousBackups",
               "dynamodb:DescribeTimeToLive", "dynamodb:ListTagsOfResource"}
TABLE_SETUP = {"dynamodb:CreateTable", "dynamodb:UpdateTable", "dynamodb:TagResource"}

# What the monitor reads of a drill run: role => keys in the runs bucket. In IAM both `*` and `?` match `/` too, so
# drill/*/index.json would open drill/<id>/result/index.json. The ID has a fixed length (ds-interfaces-v1.md, section 6:
# dr-<YYYYMMDDTHHMMSSZ>-<8 hex>). With one `?` for each character the folder after it stands at a fixed place.
DRILL_RUN = "drill/dr-????????T??????Z-????????/"
RUN_FORMS = {"rl-ds-fn-monitor": {DRILL_RUN + "batches/*", DRILL_RUN + "labels/*", DRILL_RUN + "index.json"}}

# A bucket that a probe creates and deletes (ds-interfaces-v1.md, "Probe resources"). Its name may carry the number of
# its brief (rl-ds-probe-b18-...); only the operator, who runs the probes, may name one.
PROBE_BUCKET = re.compile(rf"rl-ds-probe-[a-z0-9-]+-{ACCOUNT}-{REGION}(/|$)")

# The operator reads whole buckets; everybody else names a prefix.
WHOLE_BUCKET = {(OPERATOR, "ReadObjects")}
AFTER_A_NAME = re.compile(r"(?<=[a-z0-9])(:\*|:log-stream:\*|/index/\*)$")


def load(golden: Path = GOLDEN) -> tuple[dict[str, dict], dict[str, dict]]:
    """The roles and the managed policies, by name."""
    return tuple({p.stem: json.loads(p.read_text(encoding="utf-8")) for p in sorted(folder.glob("*.json"))}
                 for folder in (golden, golden / "managed"))


def as_list(value) -> list:
    return value if isinstance(value, list) else [value]


def size(policy: dict) -> int:
    """With an account ID of 12 digits in place of the shorter placeholder."""
    return len(re.sub(r"\s", "", json.dumps(policy)).replace(ACCOUNT, "0" * 12))


def policies(roles: dict, managed: dict) -> list[tuple[str, tuple[str, ...], dict]]:
    """Every permission policy: its name, the roles that have it, the document."""
    inline = [(name, (role,), policy) for role, document in roles.items() for name, policy in document["inline_policies"].items()]
    return inline + [(name, tuple(document["attached_to"]), document["policy"]) for name, document in managed.items()]


def sizes(roles: dict, managed: dict) -> list[tuple[int, int, str]]:
    return ([(sum(map(size, role["inline_policies"].values())), INLINE_LIMIT, f"{name} inline") for name, role in roles.items()]
            + [(size(document["policy"]), MANAGED_LIMIT, f"{name} managed") for name, document in managed.items()]
            + [(size(role["trust_policy"]), TRUST_LIMIT, f"{name} trust") for name, role in roles.items()])


def part_problems(name: str, statements: list[dict]) -> list[str]:
    """A part is what a brief adds to a role of Brief 16."""
    problems = []
    for s in statements:
        sid = f"{name}/{s.get('Sid')}"
        if s.get("Effect") != "Allow":
            problems.append(f"{sid}: a part holds Allow statements only")
        if any(a.lower().startswith(("iam:", "sts:")) for a in as_list(s.get("Action", []))):
            problems.append(f"{sid}: no IAM or STS action in a part")
        if any(re.search(r"rl-ds-[A-Za-z0-9_-]*[*?]", r) for r in as_list(s.get("Resource", []))):
            problems.append(f"{sid}: a part names its resources, never rl-ds-*")
    return problems


def resource_problems(sid: str, resource: str, roles: tuple[str, ...], whole_bucket: bool) -> list[str]:
    """One ARN of an Allow: this account, this Region, this lab, one name."""
    parts = resource.split(":", 5)
    if len(parts) != 6 or parts[:2] != ["arn", "aws"] or any("*" in p or "?" in p for p in parts[:5]):
        return [f"{sid}: {resource} is not an ARN with a service, a Region and an account"]
    service, region, account, name = parts[2:]
    expected = {"s3": ("", ""), "iam": ("", ACCOUNT)}.get(service, (REGION, ACCOUNT))
    if (region, account) != expected:
        return [f"{sid}: {resource} is not in this account and Region"]
    if service == "s3":
        if resource == STATE_BUCKET or resource.startswith(f"{STATE_BUCKET}/project52/"):
            if not set(roles) <= {PLAN, APPLY}:
                return [f"{sid}: only {PLAN} and {APPLY} use the state bucket"]
            if "/bootstrap/" in resource:
                return [f"{sid}: nobody but the owner uses the state of the bootstrap"]
        elif not (re.match(rf"rl-ds-[a-z-]+-{ACCOUNT}-{REGION}(/|$)", name)
                  or set(roles) <= {OPERATOR} and PROBE_BUCKET.match(name)):
            return [f"{sid}: {resource} is not a bucket of this lab"]
        bucket, _, key = name.partition("/")
        if bucket == f"rl-ds-runs-{ACCOUNT}-{REGION}" and len(roles) == 1 and key in RUN_FORMS.get(roles[0], ()):
            return []
        exact = not re.search(r"[*?]", bucket + key) or re.fullmatch(r"[^*?]+/\*", key) or (whole_bucket and key == "*")
        return [] if exact else [f"{sid}: {resource} has a wildcard that is not the end of a prefix"]
    if "rl-ds-" not in name and "/rl/ds/" not in name:
        return [f"{sid}: {resource} does not belong to this lab"]
    if re.search(r"[*?]", AFTER_A_NAME.sub("", name)):
        return [f"{sid}: {resource} does not name one resource"]
    return []


def shared_table_problems(sid: str, roles: tuple[str, ...], actions: list[str], resources: list[str], condition: dict) -> list[str]:
    """The lease and the budget: whoever writes another item there can stop the queue or lift a cap."""
    problems = []
    for table in ("rl-ds-locks", "rl-ds-budget"):
        if not any(r.endswith((f":table/{table}", f":table/{table}/*")) for r in resources):
            continue
        writes = set(actions) - TABLE_READS
        if not writes or (roles == (APPLY,) and writes <= TABLE_SETUP):
            continue
        keys = set(as_list(condition.get("ForAnyValue:StringEquals", {}).get("dynamodb:LeadingKeys", [])))
        allowed = set.union(set(), *(SHARED_ITEMS.get((role, table), set()) for role in roles))
        if not set(actions) <= ONE_ITEM or not keys or not keys <= allowed:
            problems.append(f"{sid}: writes to {table} name their item in dynamodb:LeadingKeys, one of {sorted(allowed)}")
    return problems


def ec2_problems(sid: str, roles: tuple[str, ...], actions: list[str], resources: list[str], condition: dict) -> list[str]:
    """An EC2 statement on a VPC, a subnet or a security group: which tags it asks for, and of whom."""
    equals = dict(condition.get("StringEquals", {}))
    created = set(as_list(equals.pop("ec2:CreateAction", [])))
    wanted, kinds = set(actions), set(resources)
    if set(condition) != {"StringEquals"} or not kinds <= {EC2_VPC, EC2_SUBNET, EC2_GROUP}:
        good, holders = False, set()
    elif equals == RESOURCE_TAGS and not created:
        good = wanted <= EC2_ON_TAGGED
        holders = {PLAN, APPLY} if wanted == {"ec2:DescribeVpcAttribute"} else {APPLY}
    elif equals == REQUEST_TAGS:
        holders = {APPLY}
        if wanted == {"ec2:CreateTags"}:
            good = bool(created) and created <= EC2_CREATES
        elif wanted == {"ec2:CreateVpc"}:
            good = not created and kinds == {EC2_VPC}
        else:
            good = not created and wanted <= {"ec2:CreateSecurityGroup", "ec2:CreateSubnet"} and EC2_VPC not in kinds
    else:
        good, holders = False, set()
    if good and set(roles) <= holders:
        return []
    return [f"{sid}: EC2 on a VPC, subnet or security group needs both tags of 20-sandbox, in {APPLY} (read: also {PLAN})"]


# The labels of the holdout are read by one role (CLAUDE.md, "Models and the sandbox").
HOLDOUT_READER = "rl-ds-ci-holdout"
HOLDOUT_OBJECT = f"arn:aws:s3:::rl-ds-holdout-{ACCOUNT}-{REGION}/"

# The sandbox function runs code of a model. Its role may manage network interfaces only because this Deny keeps
# every call that the code itself would make away from them and from everything else but its log.
SANDBOX_DENY = {
    "Sid": "DenyCodeAllButLogs", "Effect": "Deny", "Resource": "*",
    "NotAction": ["logs:CreateLogStream", "logs:PutLogEvents"],
    "Condition": {"ArnEquals": {"lambda:SourceFunctionArn": f"arn:aws:lambda:{REGION}:{ACCOUNT}:function:rl-ds-sandbox"}},
}


def statement_problems(name: str, roles: tuple[str, ...], s: dict) -> list[str]:
    sid = f"{name}/{s.get('Sid')}"
    if s["Effect"] == "Deny":
        return []
    if set(s) - {"Sid", "Effect", "Action", "Resource", "Condition"} or not {"Action", "Resource"} <= set(s):
        return [f"{sid}: an Allow has Action and Resource, never NotAction, NotResource or Principal"]
    actions, resources, condition = as_list(s["Action"]), as_list(s["Resource"]), s.get("Condition", {})
    equals = condition.get("StringEquals", {})
    if name == PASS_ROLE:
        return []  # pass_role_problems compares the whole policy
    if any(a.lower().startswith(("iam:", "sts:")) for a in actions):
        reads_function_roles = actions == ["iam:GetRole"] and resources == [FUNCTION_ROLE_PATTERN]
        if reads_function_roles and set(roles) <= {PLAN, APPLY, OPERATOR} and name in OWN_ROLES:
            return []
        return [f"{sid}: no IAM or STS action, except iam:GetRole on rl-ds-fn-* in {PLAN}, {APPLY} and {OPERATOR}"]
    problems = []
    if any("*" in a or "?" in a for a in actions):
        problems.append(f"{sid}: wildcard in an action")
    if any(a.lower().startswith("bedrock") for a in actions):
        if (name, actions, resources) != (EVAL, ["bedrock:InvokeModel"], [NOVA_LITE]):
            problems.append(f"{sid}: only {EVAL} calls a model, and only Nova Lite in {REGION}")
        return problems
    if "lambda:AddPermission" in actions:
        if equals.get("lambda:Principal") != FUNCTION_CALLER or not set(roles) <= {APPLY, OPERATOR}:
            problems.append(f"{sid}: lambda:AddPermission needs lambda:Principal = {FUNCTION_CALLER}, in {APPLY} or {OPERATOR}")
    if any(a.startswith("s3:") for a in actions) and actions != ["s3:CreateBucket"] and equals.get("s3:ResourceAccount") != ACCOUNT:
        problems.append(f"{sid}: an S3 statement needs s3:ResourceAccount, a bucket ARN names no account")
    problems += shared_table_problems(sid, roles, actions, resources, condition)
    if any(a.startswith("s3:GetObject") for a in actions) and set(roles) != {HOLDOUT_READER}:
        if any(r.startswith(HOLDOUT_OBJECT) for r in resources):
            problems.append(f"{sid}: only {HOLDOUT_READER} reads an object of the holdout bucket")
    if (name, s) == SANDBOX_INTERFACES:
        return problems
    if any(a.startswith("ec2:") for a in actions) and resources != ["*"]:
        return problems + ec2_problems(sid, roles, actions, resources, condition)
    for resource in resources:
        if resource != "*":
            problems += resource_problems(sid, resource, roles, (name, s.get("Sid")) in WHOLE_BUCKET)
            continue
        for action in actions:
            key, value = STAR_ACTIONS.get(action, (None, None))
            if key is None:
                problems.append(f'{sid}: "Resource": "*" with {action}')
            elif not set(roles) <= STAR_HOLDERS.get(action, set(roles)):
                problems.append(f"{sid}: {action} is only for {sorted(STAR_HOLDERS[action])}")
            elif equals.get(key) != value:
                problems.append(f'{sid}: "Resource": "*" without {key} = {value}')
    return problems


def pass_role_problems(roles: dict, managed: dict) -> list[str]:
    """Exactly one Allow of iam:PassRole, in one managed policy, attached to two roles."""
    wanted = {"Sid": "PassFunctionRolesToLambda", "Effect": "Allow", "Action": "iam:PassRole", "Resource": FUNCTION_ROLE_PATTERN,
              "Condition": {"StringEquals": {"iam:PassedToService": "lambda.amazonaws.com"}}}
    problems = []
    if managed.get(PASS_ROLE, {}).get("policy", {}).get("Statement") != [wanted]:
        problems.append(f"{PASS_ROLE}: iam:PassRole is one statement, for roles rl-ds-fn-* and Lambda only")
    if managed.get(PASS_ROLE, {}).get("attached_to") != sorted([APPLY, OPERATOR]):
        problems.append(f"{PASS_ROLE}: attached to {APPLY} and {OPERATOR}, to no other role")
    count = sum(any(a.lower() == "iam:passrole" for a in as_list(s.get("Action", [])))
                for _, _, policy in policies(roles, managed) for s in policy["Statement"] if s["Effect"] == "Allow")
    return problems + ([f"iam:PassRole is allowed in {count} statements, not in one"] if count != 1 else [])


def expected_trust(name: str) -> list[dict]:
    """The statements that ds-interfaces-v1.md and docs/lab-settings.md give a role of a workflow or a function."""
    if name in FUNCTION_ROLES:
        return [{"Sid": "LambdaService", "Effect": "Allow", "Principal": {"Service": "lambda.amazonaws.com"}, "Action": "sts:AssumeRole"}]
    _, file, subjects = CI_ROLES[name]
    statements = []
    for subject in subjects:
        claims = {"aud": "sts.amazonaws.com", "sub": SUB + subject}
        if subject == "pull_request":
            sid = "GitHubPullRequest"
            claims["workflow"] = PULL_REQUEST_WORKFLOW
        else:
            sid = "GitHubMain" if subject == MAIN else "GitHubEnvironment"
            claims["job_workflow_ref"] = f"{WORKFLOWS}{file}@refs/heads/main"
            if subject != MAIN:
                claims["ref"] = "refs/heads/main"
        statements.append({
            "Sid": sid, "Effect": "Allow", "Action": "sts:AssumeRoleWithWebIdentity",
            "Principal": {"Federated": f"arn:aws:iam::{ACCOUNT}:oidc-provider/{OIDC[:-1]}"},
            "Condition": {"StringEquals": {OIDC + claim: value for claim, value in claims.items()}},
        })
    return statements


def trust_problems(name: str, role: dict) -> list[str]:
    statements = role["trust_policy"]["Statement"]
    if name == OPERATOR:
        (s, *more) = statements
        identities = as_list(s.get("Principal", {}).get("AWS", []))
        good = (not more and set(s) == {"Sid", "Effect", "Principal", "Action"} and set(s["Principal"]) == {"AWS"} and s["Effect"] == "Allow"
                and s["Action"] == "sts:AssumeRole" and identities
                and all(re.fullmatch(rf"arn:aws:iam::{ACCOUNT}:(user|role)/[A-Za-z0-9+=,.@_/-]+", i) and "claude" not in i.lower() for i in identities))
        return [] if good else [f"{name} trust: named identities of the owner only, never claude-ro"]
    return [] if statements == expected_trust(name) else [f"{name} trust: not the statements of ds-interfaces-v1.md, section 3"]


def problems(roles: dict, managed: dict) -> list[str]:
    found = [f"{name}: the role is missing" for name in OWN_ROLES if name not in roles]
    if found:
        return found
    for name, role in roles.items():
        if name not in BRIEF_OF:
            found.append(f"{name}: not a role of ds-interfaces-v1.md, section 3")
            continue
        session = LONG_SESSION.get(name, 3600)
        if (role["path"], role["max_session_duration"], role["exclusive_inline"]) != ("/rl/ds/", session, [name]) or set(role["inline_policies"]) != {name}:
            found.append(f"{name}: path /rl/ds/, sessions of {session} s, one inline policy named like the role")
        expected = sorted(key for key, document in managed.items() if name in document["attached_to"])
        if sorted(role["managed_policies"]) != expected:
            found.append(f"{name}: attached managed policies {role['managed_policies']}, expected {expected}")
        found += trust_problems(name, role)
    for name, holders, policy in policies(roles, managed):
        sids = [s.get("Sid") for s in policy["Statement"]]
        if None in sids or len(set(sids)) != len(sids):
            found.append(f"{name}: every statement has a Sid of its own")
        for s in policy["Statement"]:
            found += statement_problems(name, holders, s)
    for name, document in managed.items():
        if name == PASS_ROLE:
            continue
        role, dash, brief = name.rpartition("-brief-")
        if role not in OWN_ROLES or brief not in BRIEFS or document["attached_to"] != [role]:
            found.append(f"{name}: a managed policy is <role of Brief 16>-brief-NN, attached to that role only")
        found += part_problems(name, document["policy"]["Statement"])
    found += pass_role_problems(roles, managed)
    name, interfaces = SANDBOX_INTERFACES
    statements = roles.get(name, {}).get("inline_policies", {}).get(name, {}).get("Statement", [])
    if interfaces in statements and SANDBOX_DENY not in statements:
        found.append(f"{name}: network interfaces on \"*\" without the Deny of {SANDBOX_DENY['Sid']}")
    return found + [f"{name}: {used} characters, the limit is {limit}" for used, limit, name in sizes(roles, managed) if used > limit]


def template_problems(repository: Path = REPOSITORY) -> list[str]:
    """The files the briefs hand in. They must be readable without Terraform, so nothing hides in a directive."""
    found = []
    for brief in BRIEFS:
        for path in sorted((repository / f"brief-{brief}" / "bootstrap" / "policies").glob("*.tftpl")):
            label, source = f"brief-{brief}/{path.name}", path.read_text(encoding="utf-8")
            if "%{" in source or re.search(r"\$\{(?![a-z_]+\})", source):
                found.append(f"{label}: only ${{name}} placeholders, no directive and no function")
            role, _, rest = path.name.partition(".")
            if rest == f"brief-{brief}.json.tftpl":
                if role not in OWN_ROLES:
                    found.append(f"{label}: a part extends a role of Brief 16 only")
                found += part_problems(label, json.loads(source)["Statement"])
            elif rest != "json.tftpl":
                found.append(f"{label}: a name the bootstrap does not read")
            elif BRIEF_OF.get(role) != brief:
                found.append(f"{label}: ds-interfaces-v1.md gives this role to no brief, or to another one")
    return found


def confirmation_problem(path: Path = HERE / "roles.yaml") -> str | None:
    """The trust policies wait for the claims of a real token (PLAN.md, step 0)."""
    flags = re.findall(r"^trust_confirmed:\s*(\S+)\s*$", path.read_text(encoding="utf-8"), re.MULTILINE)
    return None if flags == ["true"] else "trust_confirmed in roles.yaml is not true: compare the trust policies with the claims of the first token"
