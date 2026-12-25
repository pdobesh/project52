"""Show that a role other than rl-ds-ci-holdout cannot read the holdout labels. Only the owner runs it.

    python -m holdout.check_denied_read --role rl-ds-operator --version-id <version of the uploaded object>

Run from brief-18/ with HOLDOUT_BUCKET set and credentials from the environment. It asks for the first byte only and
throws the body away, so a broken policy shows no label. "AccessDenied" alone is weak evidence: a missing object or
a missing Allow looks the same. So "denied_by_bucket_policy" needs an error that names an explicit deny in a
resource-based policy. AWS may name the identity policy of the role instead; the refusal holds, but it says nothing
about the seal of the bucket, so it is recorded as "denied_by_identity_policy" and stays unclear. That the object exists is shown by the version ID of the upload and by the scoring run.
Exit codes: 0 both reads denied by the bucket policy, 1 a read went through, 2 unclear.
"""

import argparse
import json
import os
import re
import sys

from holdout.score import LABEL_KEY, REGION

ROLES = ("rl-ds-operator", "rl-ds-ci-apply")
EXPLICIT = re.compile(r"explicit deny in (?:a |an )?(resource|identity)-based policy", re.IGNORECASE)
WORDS = {"resource": "denied_by_bucket_policy", "identity": "denied_by_identity_policy"}


def classify(read) -> str:
    """Tries the read. Returns a constant, never the error text: that holds the account ID."""
    try:
        read()
    except Exception as error:
        details = getattr(error, "response", {}).get("Error", {})
        if details.get("Code") != "AccessDenied":
            return "unclear"
        named = EXPLICIT.search(details.get("Message", ""))
        return WORDS[named.group(1).lower()] if named else "denied_reason_not_named"
    return "read_went_through"


def check(client, bucket: str, version: str) -> dict:
    first_byte = {"Bucket": bucket, "Key": LABEL_KEY, "Range": "bytes=0-0"}
    return {
        "current_version": classify(lambda: client.get_object(**first_byte)),
        "named_version": classify(lambda: client.get_object(**first_byte, VersionId=version)),
    }


def exit_code(result: dict) -> int:
    if "read_went_through" in result.values():
        return 1
    return 0 if set(result.values()) == {"denied_by_bucket_policy"} else 2


def assumed_role(arn: str) -> str | None:
    """Role name in the ARN of a session; the path of the role is not part of that form."""
    match = re.fullmatch(r"arn:[a-z-]+:sts::[^:]+:assumed-role/([^/]+)/[^/]+", arn)
    return match.group(1) if match else None


def main(arguments: list[str]) -> int:
    parser = argparse.ArgumentParser(description="Try to read the holdout labels and expect a refusal")
    parser.add_argument("--role", required=True, choices=ROLES)
    parser.add_argument("--version-id", required=True)
    options = parser.parse_args(arguments)
    import boto3

    if assumed_role(boto3.client("sts", region_name=REGION).get_caller_identity()["Arn"]) != options.role:
        print("check_denied_read: the credentials belong to another identity", file=sys.stderr)
        return 2
    result = check(boto3.client("s3", region_name=REGION), os.environ["HOLDOUT_BUCKET"], options.version_id)
    print(json.dumps({"key": LABEL_KEY, "role": options.role, **result}, sort_keys=True))
    return exit_code(result)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
