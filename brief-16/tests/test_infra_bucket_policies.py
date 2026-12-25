"""What the bucket policies of 16-base allow and deny. `terraform test` compares the same golden files with the stack."""

import json
import re
from fnmatch import fnmatchcase
from functools import lru_cache
from pathlib import Path

import pytest

BRIEF = Path(__file__).resolve().parents[1]
GOLDEN = BRIEF / "infra/16-base/tests/golden"
ROLE = "arn:aws:iam::<ACCT>:role/rl/ds/"
ADMIN = "arn:aws:iam::<ACCT>:role/some-admin"
PUT, DELETE, DELETE_VERSION = "s3:PutObject", "s3:DeleteObject", "s3:DeleteObjectVersion"


@lru_cache
def load(bucket):
    return json.loads((GOLDEN / f"{bucket}-bucket-policy.json").read_text(encoding="utf-8"))["Statement"]


def as_list(value):
    return value if isinstance(value, list) else [value]


def matches(operator, key, expected, request):
    value = request.get(key)
    if operator == "Null":
        return (value is None) == (expected == "true")
    if operator == "Bool":
        return value == expected
    if operator == "ArnLike":
        return value is not None and fnmatchcase(value, expected)
    if operator == "ArnNotEquals":
        return value != expected
    raise AssertionError(f"unknown operator {operator}")


def denied(bucket, principal, action, key=None, header=True, creates=True, tls=True):
    """The Sids of the statements that refuse a request."""
    resource = f"arn:aws:s3:::rl-ds-{bucket}-<ACCT>-eu-north-1" + (f"/{key}" if key else "")
    request = {"aws:PrincipalArn": principal, "aws:SecureTransport": "true" if tls else "false"}
    if action == PUT:
        request["s3:ObjectCreationOperation"] = "true" if creates else "false"
        if header:
            request["s3:if-none-match"] = "*"
    return [
        s["Sid"] for s in load(bucket)
        if any(fnmatchcase(action, a) for a in as_list(s["Action"]))
        and any(fnmatchcase(resource, r) for r in as_list(s["Resource"]))
        and all(matches(op, k, v, request) for op, block in s["Condition"].items() for k, v in block.items())
    ]


def table_of_the_interfaces():
    """(bucket, prefix, writer) from ds-interfaces-v1.md, section 3."""
    text = (BRIEF.parent / "ds-interfaces-v1.md").read_text(encoding="utf-8")
    section = text.split("**Buckets**", 1)[1].split("**Other names**", 1)[0]
    rows, bucket = [], None
    for line in section.splitlines():
        cells = [cell.strip() for cell in line.strip()[1:-1].split("|")]
        if not line.startswith("|") or len(cells) != 3 or cells[0].startswith(("Bucket", "---")):
            continue
        found = re.search(r"`rl-ds-(\w+)`", cells[0])
        bucket = found.group(1) if found else bucket
        if bucket not in ("registry", "runs"):
            continue
        groups = cells[1].split(";")
        writers = re.findall(r"`(rl-ds-[a-z-]+)`", cells[2])
        for number, group in enumerate(groups):
            for prefix in re.findall(r"`([a-z-]+/)", group):
                rows.append((bucket, prefix, writers[number if len(writers) > 1 else 0]))
    return rows


TABLE = table_of_the_interfaces()


def test_the_table_was_read():
    assert len(TABLE) == 16
    assert ("runs", "audit/", "rl-ds-fn-audit") in TABLE and ("registry", "models/", "rl-ds-ci-train") in TABLE


@pytest.mark.parametrize("bucket,prefix,writer", TABLE)
def test_only_the_writer_of_the_interfaces_may_write(bucket, prefix, writer):
    assert denied(bucket, ROLE + writer, PUT, prefix + "x") == []
    for other in {row[2] for row in TABLE} - {writer}:
        assert denied(bucket, ROLE + other, PUT, prefix + "x"), other
    assert denied(bucket, ADMIN, PUT, prefix + "x")


@pytest.mark.parametrize("bucket,prefix,writer", [
    ("registry", "models/", "rl-ds-ci-train"), ("registry", "snapshots/", "rl-ds-ci-train"),
    ("runs", "runs/", "rl-ds-ci-eval"),
])
def test_write_once(bucket, prefix, writer):
    role = ROLE + writer
    assert denied(bucket, role, PUT, prefix + "x", header=False) == ["DenyOverwrite"]
    assert denied(bucket, role, PUT, prefix + "x", header=True) == []
    # A part of a multipart upload has no such header; completing it creates the object and needs it.
    assert denied(bucket, role, PUT, prefix + "x", header=False, creates=False) == []
    assert denied(bucket, role, DELETE, prefix + "x") == ["DenyDeleteByLabRoles"]
    assert denied(bucket, role, DELETE_VERSION, prefix + "x") == ["DenyDeleteByLabRoles"]


def test_other_prefixes_need_no_header():
    assert denied("registry", ROLE + "rl-ds-operator", PUT, "probe/x", header=False) == []
    assert denied("registry", ROLE + "rl-ds-operator", DELETE, "probe/x") == []


@pytest.mark.parametrize("bucket", ["registry", "runs"])
def test_the_owner_can_tear_down(bucket):
    for action in (DELETE, DELETE_VERSION):
        for prefix in {row[1] for row in TABLE if row[0] == bucket}:
            assert denied(bucket, ADMIN, action, prefix + "x") == []
    for action in ("s3:DeleteBucket", "s3:PutBucketPolicy", "s3:DeleteBucketPolicy", "s3:ListBucketVersions"):
        assert denied(bucket, ADMIN, action) == []
    assert denied(bucket, ADMIN, "s3:DeleteBucket", tls=False) == ["DenyInsecureTransport"]


@pytest.mark.parametrize("bucket", ["registry", "runs"])
def test_no_role_is_a_principal(bucket):
    """S3 refuses a policy with a missing role in Principal, and most of these roles come later."""
    assert all(s["Principal"] == "*" and s["Effect"] == "Deny" for s in load(bucket))
