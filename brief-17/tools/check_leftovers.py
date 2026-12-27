"""Lists what is left after terraform destroy of 17-serve. Read-only; output is masked."""
import argparse
import re
import sys

ACCOUNT = re.compile(r"(?<![0-9a-zA-Z])\d{12}(?![0-9a-zA-Z])")
LOG_PREFIX = "/aws/lambda/rl-ds-model"
PARAMETER = "/rl/ds/model/enabled"
# By name: the operator policy cannot grant DescribeAlarms for a name prefix.
ALARMS = ["rl-ds-model-errors", "rl-ds-model-duration", "rl-ds-probe-alarm"]
PREFIXES = {"registry": ("snapshots/", "models/", "releases/", "packages/17-serve/"),
            "runs": ("inference-log/", "labels/", "release-log/")}


def collect(logs, ssm, cloudwatch, s3, table, buckets):
    """Arguments are boto3 clients (table: a Table resource) or fakes."""
    lines = []
    for page in logs.get_paginator("describe_log_groups").paginate(logGroupNamePrefix=LOG_PREFIX):
        lines += [f"log group {group['logGroupName']}" for group in page["logGroups"]]
    found = ssm.describe_parameters(
        ParameterFilters=[{"Key": "Name", "Values": [PARAMETER]}])["Parameters"]
    lines += [f"parameter {entry['Name']}" for entry in found]
    lines += [f"alarm {alarm['AlarmName']}"
              for alarm in cloudwatch.describe_alarms(AlarmNames=ALARMS)["MetricAlarms"]]
    for name, prefixes in PREFIXES.items():
        for prefix in prefixes:
            versions = markers = 0
            for page in s3.get_paginator("list_object_versions").paginate(
                    Bucket=buckets[name], Prefix=prefix):
                versions += len(page.get("Versions", []))
                markers += len(page.get("DeleteMarkers", []))
            if versions or markers:
                lines.append(f"{name} bucket {prefix}: {versions} object versions, "
                             f"{markers} delete markers")
    query = {"KeyConditionExpression": "model_id = :m",
             "ExpressionAttributeValues": {":m": "triage-clf"}}
    while True:
        page = table.query(**query)
        lines += [f"registry item {item['item_id']}" for item in page["Items"]]
        if "LastEvaluatedKey" not in page:
            break
        query["ExclusiveStartKey"] = page["LastEvaluatedKey"]
    return [ACCOUNT.sub("<ACCT>", line) for line in lines]


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--registry-bucket", required=True)
    parser.add_argument("--runs-bucket", required=True)
    args = parser.parse_args(argv)

    import boto3

    session = boto3.session.Session(region_name="eu-north-1")
    lines = collect(session.client("logs"), session.client("ssm"), session.client("cloudwatch"),
                    session.client("s3"), session.resource("dynamodb").Table("rl-ds-registry"),
                    {"registry": args.registry_bucket, "runs": args.runs_bucket})
    print("\n".join(lines) if lines else "nothing left")
    return 0


if __name__ == "__main__":
    sys.exit(main())
