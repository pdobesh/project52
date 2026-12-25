"""What is left of the stack 20-sandbox in AWS. Reads only; for the owner, in WSL.

    WSLENV=AWS_PROFILE AWS_PROFILE=<read profile> python3 brief-20/tools/leftovers.py

Network interfaces of the sandbox function are made by Lambda, not by Terraform. A destroy does
not remove one that Lambda failed to release, and it blocks the subnet, the security group and
the VPC; they are listed by state.

Prints counts and neutral names, no ARN and no account ID. Calls the AWS CLI ($AWS_CLI, default
aws.exe). Exit codes: 0 nothing left, 3 something left, 2 a check could not run.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys

REGION = "eu-north-1"
FUNCTIONS = ("rl-ds-sandbox", "rl-ds-analyst")
SWITCH = "/rl/ds/agent/enabled"
ENI_DESCRIPTION = "AWS Lambda VPC ENI-rl-ds-sandbox*"
TAGGED = "Name=tag:ManagedBy,Values=20-sandbox"
# Evidence and packages stay until the buckets of 16-base are emptied; only the owner does that.
KEPT = (("registry", "packages/20-sandbox/"), ("runs", "exec/"), ("runs", "sandbox-drills/"))
GONE = ("ResourceNotFoundException", "ParameterNotFound", "NoSuchBucket")


class Unknown(Exception):
    pass


def mask(text: str) -> str:
    return re.sub(r"(?<!\d)\d{12}(?!\d)", "<ACCT>", text)


class Aws:
    def __init__(self, run=subprocess.run, cli: str | None = None):
        self.run = run
        self.cli = cli or os.environ.get("AWS_CLI", "aws.exe")

    def __call__(self, *arguments: str):
        """The parsed answer, None when the thing does not exist."""
        try:
            done = self.run([self.cli, *arguments, "--region", REGION, "--output", "json"],
                            capture_output=True, text=True, encoding="utf-8", errors="replace",
                            check=False)
        except OSError:
            raise Unknown("the AWS CLI cannot be started") from None
        if done.returncode:
            if any(code in done.stderr for code in GONE):
                return None
            found = re.search(r"\(([A-Za-z.]+)\)", done.stderr)
            raise Unknown(found.group(1) if found else "the call failed")
        return json.loads(done.stdout) if done.stdout.strip() else {}


def _count(aws: Aws, field: str, *arguments: str) -> int:
    return len((aws(*arguments) or {}).get(field) or [])


def interfaces(aws: Aws, function_left: bool) -> tuple[int, list[str]]:
    """Number of network interfaces of the sandbox and what to do about them."""
    answer = aws("ec2", "describe-network-interfaces", "--filters",
                 f"Name=description,Values={ENI_DESCRIPTION}") or {}
    found = answer.get("NetworkInterfaces") or []
    if not found:
        return 0, ["network interfaces: none"]
    if function_left:
        return len(found), [f"network interfaces: {len(found)}, in use while the function exists"]
    orphaned = [i for i in found
                if i.get("Status") == "available" or i.get("InterfaceType") == "interface"]
    lines = []
    if orphaned:
        lines.append(
            f"network interfaces: {len(orphaned)} ORPHANED. A destroy does not remove them; the "
            "owner deletes them by hand (EC2 console, Network Interfaces, description "
            f"'{ENI_DESCRIPTION}'), then runs the destroy again.")
    if len(found) > len(orphaned):
        lines.append(f"network interfaces: {len(found) - len(orphaned)} still held by Lambda; "
                     "it needs up to 20 minutes, then run this again")
    return len(found), lines


def report(aws: Aws, account: str) -> tuple[list[str], int]:
    """Lines to print and the exit code."""
    lines, left, unknown = [], [], []

    def check(name: str, count) -> int:
        try:
            number = count()
        except Unknown as error:
            unknown.append(name)
            lines.append(f"{name}: not verified ({mask(str(error))})")
            return 0
        lines.append(f"{name}: {'none' if not number else f'{number} LEFT'}")
        if number:
            left.append(name)
        return number

    functions = 0
    for name in FUNCTIONS:
        functions_before = len(unknown)
        functions += check(f"function {name}", lambda n=name: int(
            aws("lambda", "get-function", "--function-name", n) is not None))
        if len(unknown) > functions_before:
            functions += 1  # unknown counts as present: never call an interface orphaned then
        check(f"log group of {name}", lambda n=name: _count(
            aws, "logGroups", "logs", "describe-log-groups",
            "--log-group-name-prefix", f"/aws/lambda/{n}"))
    check(f"parameter {SWITCH}", lambda: int(
        aws("ssm", "get-parameter", "--name", SWITCH) is not None))
    try:
        number, found = interfaces(aws, functions > 0)
        lines.extend(found)
        if number:
            left.append("network interfaces")
    except Unknown as error:
        unknown.append("network interfaces")
        lines.append(f"network interfaces: not verified ({mask(str(error))})")
    for name, operation, field in (("VPC", "describe-vpcs", "Vpcs"),
                                   ("subnet", "describe-subnets", "Subnets"),
                                   ("security group", "describe-security-groups",
                                    "SecurityGroups")):
        check(name, lambda o=operation, f=field: _count(aws, f, "ec2", o, "--filters", TAGGED))
    for bucket, prefix in KEPT:
        try:
            answer = aws("s3api", "list-object-versions", "--bucket",
                         f"rl-ds-{bucket}-{account}-{REGION}", "--prefix", prefix) or {}
            lines.append(f"{prefix}: {len(answer.get('Versions') or [])} versions, "
                         f"{len(answer.get('DeleteMarkers') or [])} delete markers (kept; "
                         "deleting them cannot be undone)")
        except Unknown as error:
            unknown.append(prefix)
            lines.append(f"{prefix}: not verified ({mask(str(error))})")
    return lines, 2 if unknown else 3 if left else 0


def main(aws: Aws | None = None) -> int:
    aws = aws or Aws()
    try:
        account = (aws("sts", "get-caller-identity") or {}).get("Account", "")
    except Unknown as error:
        print(f"leftovers: no AWS identity ({mask(str(error))})", file=sys.stderr)
        return 2
    if not re.fullmatch(r"\d{12}", account):
        print("leftovers: the account could not be read", file=sys.stderr)
        return 2
    lines, code = report(aws, account)
    print("\n".join(mask(line) for line in lines))
    return code


if __name__ == "__main__":
    sys.exit(main())
