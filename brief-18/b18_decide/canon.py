"""Canonical bytes and hashes.

JSON objects (the policy, a request) hash their canonical JSON: sorted keys, no spaces, UTF-8, one
LF at the end. The analysis plan is YAML and hashes the form of brief-16/plan/planfile.py; PyYAML is
imported only there, because the Lambda package does not carry it.
"""
import hashlib
import json


def canonical_bytes(obj) -> bytes:
    text = json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)
    return (text + "\n").encode("utf-8")


def sha256_obj(obj) -> str:
    return hashlib.sha256(canonical_bytes(obj)).hexdigest()


def plan_canonical_bytes(plan) -> bytes:
    import yaml

    text = yaml.safe_dump(
        plan, sort_keys=True, allow_unicode=True, default_flow_style=False, width=float("inf")
    )
    return text.encode("utf-8")


def plan_sha256(plan) -> str:
    return hashlib.sha256(plan_canonical_bytes(plan)).hexdigest()
