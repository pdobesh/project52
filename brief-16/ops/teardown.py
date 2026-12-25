"""What is left of the lab in AWS, and emptying the two buckets of 16-base. For the owner, in WSL (ops/README.md).

    python3 brief-16/ops/teardown.py                                     read only: what is still there
    python3 brief-16/ops/teardown.py empty --bucket runs                 read only: what would be deleted
    python3 brief-16/ops/teardown.py empty --bucket runs --delete-all-versions-of runs
                                                                         deletes every version, for good

Exit codes of the first form: 0 nothing left, 3 something left, 2 a check could not run, so the answer is unknown.

It calls the AWS CLI ($AWS_CLI, default aws.exe, because the sign-in is on Windows) with the profile of the command
and prints no account ID. Standard library only.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
from mask import mask  # noqa: E402

REGION = "eu-north-1"
BUCKETS = ("registry", "runs")
BATCH = 500  # versions per request; S3 takes at most 1,000


class AwsError(Exception):
    """The AWS CLI refused a call."""


class Aws:
    def __init__(self, run=subprocess.run, cli: str | None = None):
        self.run = run
        self.cli = cli or os.environ.get("AWS_CLI", "aws.exe")
        self.account: str | None = None

    def __call__(self, *arguments: str) -> dict:
        done = self.run([self.cli, *arguments, "--region", REGION, "--output", "json"],
                        capture_output=True, text=True, encoding="utf-8", errors="replace", check=False)
        if done.returncode:
            raise AwsError(" ".join(done.stderr.split()[:60]))
        return json.loads(done.stdout) if done.stdout.strip() else {}

    def sign_in(self) -> str:
        self.account = self("sts", "get-caller-identity").get("Account", "")
        if not re.fullmatch(r"[0-9]{12}", self.account):
            raise AwsError("the account could not be read")
        return self.account

    def bucket(self, name: str) -> str:
        return f"rl-ds-{name}-{self.account}-{REGION}"


def names(answer: dict, field: str, key: str | None = None) -> list[str]:
    return [item if key is None else item[key] for item in answer.get(field) or []]


def of_lab(found: list[str]) -> list[str]:
    return [name for name in found if name.startswith("rl-ds-")]


def lab_buckets(aws: Aws) -> list[str]:
    return of_lab(names(aws("s3api", "list-buckets"), "Buckets", "Name"))


def object_versions(aws: Aws) -> list[str]:
    left = []
    for bucket in lab_buckets(aws):
        answer = aws("s3api", "list-object-versions", "--bucket", bucket)
        versions, markers = len(answer.get("Versions") or []), len(answer.get("DeleteMarkers") or [])
        parts = len(aws("s3api", "list-multipart-uploads", "--bucket", bucket).get("Uploads") or [])
        if versions or markers or parts:
            left.append(f"{bucket}: {versions} versions, {markers} delete markers, {parts} unfinished uploads")
    return left


def anomaly_models(aws: Aws) -> list[str]:
    left = []
    for item in aws("cloudwatch", "describe-anomaly-detectors").get("AnomalyDetectors") or []:
        text = json.dumps(item)
        if '"RL/DS"' in text or '"rl-ds-' in text:
            metric = item.get("SingleMetricAnomalyDetector") or item
            left.append(f"{metric.get('Namespace', '?')} {metric.get('MetricName', '?')}")
    return left


def stored_plans(aws: Aws) -> list[str]:
    answer = aws("s3api", "list-objects-v2", "--bucket", f"tfstate-{aws.account}-{REGION}",
                 "--prefix", "project52/plans/")
    return names(answer, "Contents", "Key")


CHECKS = {
    "log groups": lambda aws: names(
        aws("logs", "describe-log-groups", "--log-group-name-pattern", "rl-ds-"), "logGroups", "logGroupName"),
    "alarms": lambda aws: [
        name for field in ("MetricAlarms", "CompositeAlarms")
        for name in names(aws("cloudwatch", "describe-alarms", "--alarm-name-prefix", "rl-ds-",
                              "--alarm-types", "MetricAlarm", "CompositeAlarm"), field, "AlarmName")],
    "anomaly models": anomaly_models,
    "parameters": lambda aws: names(
        aws("ssm", "describe-parameters", "--parameter-filters", "Key=Name,Option=BeginsWith,Values=/rl/ds/"),
        "Parameters", "Name"),
    "buckets": lab_buckets,
    "object versions": object_versions,
    "tables": lambda aws: of_lab(names(aws("dynamodb", "list-tables"), "TableNames")),
    "functions": lambda aws: of_lab(names(aws("lambda", "list-functions"), "Functions", "FunctionName")),
    "event rules": lambda aws: names(aws("events", "list-rules", "--name-prefix", "rl-ds-"), "Rules", "Name"),
    "schedules": lambda aws: names(
        aws("scheduler", "list-schedules", "--name-prefix", "rl-ds-"), "Schedules", "Name"),
    "networks": lambda aws: names(
        aws("ec2", "describe-vpcs", "--filters", "Name=tag:Repo,Values=project52"), "Vpcs", "VpcId"),
    "roles": lambda aws: names(aws("iam", "list-roles", "--path-prefix", "/rl/ds/"), "Roles", "RoleName"),
    "managed policies": lambda aws: names(
        aws("iam", "list-policies", "--scope", "Local", "--path-prefix", "/rl/ds/"), "Policies", "PolicyName"),
    "stored plans": stored_plans,
}


def leftovers(aws: Aws, show) -> int:
    aws.sign_in()
    left = unknown = 0
    for title, check in CHECKS.items():
        try:
            found = sorted(check(aws))
        except AwsError as error:
            unknown += 1
            show(f"{title}: NOT CHECKED, {error}")
            continue
        left += len(found)
        show(f"{title}: {len(found)}")
        for line in found:
            show(f"  {line}")
    if unknown:
        show(f"Unknown: {unknown} of {len(CHECKS)} checks could not run.")
        return 2
    show("Something is left." if left else "Nothing is left.")
    return 3 if left else 0


def cli_path(cli: str, path: Path, run=subprocess.run) -> str:
    """The path as the AWS CLI reads it: a Windows program needs a Windows path."""
    if not cli.endswith(".exe"):
        return str(path)
    return run(["wslpath", "-w", str(path)], capture_output=True, text=True, check=True).stdout.strip()


def empty(aws: Aws, name: str, confirmed: str | None, show, scratch: Path) -> int:
    aws.sign_in()
    bucket = aws.bucket(name)
    answer = aws("s3api", "list-object-versions", "--bucket", bucket)
    targets = [
        {"Key": item["Key"], "VersionId": item["VersionId"]}
        for field in ("Versions", "DeleteMarkers") for item in answer.get(field) or []
    ]
    uploads = aws("s3api", "list-multipart-uploads", "--bucket", bucket).get("Uploads") or []
    prefixes: dict[str, int] = {}
    for item in targets:
        prefix = item["Key"].split("/", 1)[0]
        prefixes[prefix] = prefixes.get(prefix, 0) + 1
    show(f"{bucket}: {len(targets)} versions and delete markers, {len(uploads)} unfinished uploads")
    for prefix, count in sorted(prefixes.items()):
        show(f"  {prefix}/: {count}")
    if confirmed is None:
        show(f"Nothing was deleted. To delete all of it for good, add: --delete-all-versions-of {name}")
        return 0

    scratch.mkdir(parents=True, exist_ok=True)
    for start in range(0, len(targets), BATCH):
        batch = targets[start:start + BATCH]
        with tempfile.TemporaryDirectory(dir=scratch) as folder:
            file = Path(folder) / "delete.json"
            file.write_text(json.dumps({"Objects": batch, "Quiet": True}), encoding="utf-8")
            result = aws("s3api", "delete-objects", "--bucket", bucket,
                         "--delete", f"file://{cli_path(aws.cli, file, aws.run)}")
        # S3 answers 200 also when it refused some of the objects.
        errors = result.get("Errors") or []
        if errors:
            raise AwsError(f"{len(errors)} objects were not deleted, first: {errors[0].get('Code')}")
        show(f"deleted {start + len(batch)} of {len(targets)}")
    for item in uploads:
        aws("s3api", "abort-multipart-upload", "--bucket", bucket, "--key", item["Key"],
            "--upload-id", item["UploadId"])
    show(f"{bucket} is empty, unless something wrote to it meanwhile: run this command again without the flag")
    return 0


def main(argv: list[str] | None = None, aws: Aws | None = None, scratch: Path = ROOT / ".scratch") -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0], allow_abbrev=False)
    commands = parser.add_subparsers(dest="command")
    command = commands.add_parser("empty", allow_abbrev=False)
    command.add_argument("--bucket", required=True, choices=BUCKETS)
    command.add_argument("--delete-all-versions-of", choices=BUCKETS, metavar="NAME")
    args = parser.parse_args(argv)
    aws = aws or Aws()

    def show(text: str, file=None) -> None:
        print(mask(text, aws.account if re.fullmatch(r"[0-9]{12}", aws.account or "") else None), file=file or sys.stdout)

    try:
        if args.command is None:
            return leftovers(aws, show)
        if args.delete_all_versions_of not in (None, args.bucket):
            parser.error("--delete-all-versions-of must repeat the name of --bucket")
        return empty(aws, args.bucket, args.delete_all_versions_of, show, scratch)
    except (AwsError, OSError, subprocess.CalledProcessError) as error:
        show(f"teardown: {error}", sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
