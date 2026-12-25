"""What is left of the stack 18-decide in AWS. Read only. For the owner, in WSL, from the root of the checkout:

    WSLENV=AWS_PROFILE AWS_PROFILE=<profile> python3 brief-18/tools/check_leftovers.py
    WSLENV=AWS_PROFILE AWS_PROFILE=<profile> python3 brief-18/tools/check_leftovers.py --before

--before runs before the destroy and expects to find everything: the positive control of the later zero.

Exit codes: 0 as expected, 3 something is left (with --before: something is missing), 2 a check could not run, so the
answer is unknown. A refused call is never read as "gone".

It calls the AWS CLI ($AWS_CLI, default aws.exe) and prints no account ID. Standard library only.
"""

import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
from mask import mask  # noqa: E402

REGION = "eu-north-1"
NOT_THERE = {"ResourceNotFoundException", "ParameterNotFound", "NoSuchBucket", "404"}
_CODE = re.compile(r"\(([A-Za-z0-9]+)\)")


class Missing(Exception):
    """AWS says that the resource does not exist."""


class Unknown(Exception):
    """The call failed for another reason."""


class Aws:
    def __init__(self, run=subprocess.run, cli=None):
        self._run, self._cli = run, cli or os.environ.get("AWS_CLI", "aws.exe")

    def __call__(self, *arguments):
        try:
            done = self._run([self._cli, *arguments, "--region", REGION, "--output", "json"],
                             capture_output=True, text=True, encoding="utf-8", errors="replace", check=False)
        except OSError as error:
            raise Unknown(type(error).__name__) from None
        if done.returncode:
            code = _CODE.search(done.stderr)
            if code and code[1] in NOT_THERE:
                raise Missing(code[1])
            raise Unknown(code[1] if code else "no error code")  # the message holds the account ID
        return json.loads(done.stdout) if done.stdout.strip() else {}


def described(*arguments):
    def check(aws, account):
        aws(*arguments)
        return True
    return check


def bucket(name):
    def check(aws, account):
        aws("s3api", "head-bucket", "--bucket", f"rl-ds-{name}-{account}-{REGION}")
        return True
    return check


def log_group(name):
    def check(aws, account):
        answer = aws("logs", "describe-log-groups", "--log-group-name-prefix", name)
        return any(item["logGroupName"] == name for item in answer.get("logGroups") or [])
    return check


def alarm(aws, account):
    return bool(aws("cloudwatch", "describe-alarms", "--alarm-names", "rl-ds-decide-audit").get("MetricAlarms"))


STACK = {
    "function rl-ds-decide": described("lambda", "get-function-configuration", "--function-name", "rl-ds-decide"),
    "function rl-ds-audit": described("lambda", "get-function-configuration", "--function-name", "rl-ds-audit"),
    "rule rl-ds-audit": described("events", "describe-rule", "--name", "rl-ds-audit"),
    "alarm rl-ds-decide-audit": alarm,
    "parameter /rl/ds/cascade/mode": described("ssm", "get-parameter", "--name", "/rl/ds/cascade/mode"),
    "table rl-ds-holdout-reads": described("dynamodb", "describe-table", "--table-name", "rl-ds-holdout-reads"),
    "table rl-ds-escalations": described("dynamodb", "describe-table", "--table-name", "rl-ds-escalations"),
    "log group of rl-ds-decide": log_group("/aws/lambda/rl-ds-decide"),
    "log group of rl-ds-audit": log_group("/aws/lambda/rl-ds-audit"),
    "holdout bucket": bucket("holdout"),
}
# The probe removes its bucket itself, so it must be gone before and after.
PROBE = {"probe bucket b18": bucket("probe-b18")}
# These objects go with the buckets of 16-base; they are counted, not judged.
OF_BASE = [("runs", "decisions/"), ("runs", "audit/"), ("runs", "holdout-scores/"), ("registry", "packages/18-decide/")]


def find(checks, aws, account):
    """name => True, False or the reason why it is not known."""
    found = {}
    for name, check in checks.items():
        try:
            found[name] = check(aws, account)
        except Missing:
            found[name] = False
        except Unknown as error:
            found[name] = str(error)
    return found


def objects(aws, account, name, prefix):
    try:
        answer = aws("s3api", "list-objects-v2", "--bucket", f"rl-ds-{name}-{account}-{REGION}", "--prefix", prefix)
        return f"{len(answer.get('Contents') or [])} objects"
    except Missing:
        return "the bucket is gone"
    except Unknown as error:
        return f"not checked ({error})"


def main(argv=None, aws=None, out=print):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0], allow_abbrev=False)
    parser.add_argument("--before", action="store_true", help="before the destroy: everything must be found")
    before = parser.parse_args(argv).before
    aws, account = aws or Aws(), None

    def show(text):
        out(mask(text, account))

    try:
        answer = aws("sts", "get-caller-identity").get("Account", "")
    except (Missing, Unknown) as error:
        show(f"UNKNOWN: no sign-in ({error})")
        return 2
    if not re.fullmatch(r"[0-9]{12}", answer):
        show("UNKNOWN: the account could not be read")
        return 2
    account = answer

    wrong = unknown = 0
    for checks, expected in ((STACK, before), (PROBE, False)):
        for name, state in find(checks, aws, account).items():
            if isinstance(state, str):
                unknown += 1
                show(f"{name}: UNKNOWN ({state})")
            else:
                wrong += state != expected
                show(f"{name}: {'found' if state else 'not found'}")
    for name, prefix in OF_BASE:
        show(f"rl-ds-{name} {prefix}: {objects(aws, account, name, prefix)}, goes with 16-base")
    if unknown:
        show(f"UNKNOWN: {unknown} checks could not run")
        return 2
    if wrong:
        show(f"{wrong} differ from what was expected")
        return 3
    show("everything is there" if before else "nothing is left")
    return 0


if __name__ == "__main__":
    sys.exit(main())
