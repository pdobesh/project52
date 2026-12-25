"""brief-16/tools/probe_safety.py and tools/mask.py. Every private value is made up and is put together here,
so that no file holds an account ID or a key."""

from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from tools.probe_safety import Masker, UnsafeEvidence, error_facts, find_private, own_names, write_evidence

ACCOUNT = "1111" + "2222" + "3333"
OTHER_ACCOUNT = "4444" + "5555" + "6666"
KEY_ID = "AKIA" + "EXAMPLE" * 2
UUID = "0a1b2c3d-1111-2222-3333-" + OTHER_ACCOUNT
TASK_ID = f"ab{ACCOUNT}cd"  # 16 hex characters with twelve digits in a row
MAIL = "someone" + "@mail.example.com"
REQUEST = "Request ID: 4442587FB7D0A2F9; S3 Extended Request ID: abcdefgh12345678="

MASK = Path(__file__).resolve().parents[2] / "tools" / "mask.py"
spec = importlib.util.spec_from_file_location("root_mask", MASK)
root_mask = importlib.util.module_from_spec(spec)
spec.loader.exec_module(root_mask)

PRIVATE = [
    f"arn:aws:iam::{ACCOUNT}:role/rl/ds/rl-ds-ci-plan is not authorized",
    f"s3://rl-ds-runs-{ACCOUNT}-eu-north-1/runs/brief-16/x/ (AccessDenied)",
    f"bucket rl-ds-runs-{ACCOUNT}-eu-north-1",
    "account 1111-2222-3333",
    OTHER_ACCOUNT,
    f"0{ACCOUNT}9",
    REQUEST,
    MAIL,
    "/home/someone/project/file",
    KEY_ID,
]


@pytest.mark.parametrize(("text", "masked"), [
    (f"bucket rl-ds-runs-{ACCOUNT}-eu-north-1", "bucket rl-ds-runs-<account>-eu-north-1"),
    (f"owner {OTHER_ACCOUNT}.", "owner <account>."),
    ("account 1111-2222-3333", "account <account>"),
    (f"User: arn:aws:sts::{ACCOUNT}:assumed-role/some-role/x is not authorized on arn:aws:s3:::x, sorry",
     "User: <arn> is not authorized on <arn>, sorry"),
    (f"cannot read s3://rl-ds-runs-{ACCOUNT}-eu-north-1/runs/x.ndjson.", "cannot read <s3 path>."),
    (f"key {KEY_ID} is not valid", "key <key id> is not valid"),
    (f"ask {MAIL}", "ask <e-mail>"),
    (f"Query {UUID} failed", "Query <id> failed"),
    ("no file C:\\Users\\Some Person\\.aws\\ca.pem", "no file C:/<home>\\.aws\\ca.pem"),
    ("no file /home/someone/ca.pem", "no file /<home>/ca.pem"),
    (f"Access Denied ({REQUEST}; Proxy: null)", "Access Denied (<request id>; S3 Extended <request id>; Proxy: null)"),
])
def test_private_text_is_replaced(text, masked):
    assert Masker(ACCOUNT).text(text) == masked


@pytest.mark.parametrize("text", [f"task {TASK_ID}", "2026-12-23T10:00:00Z", "123456789" + "0123 bytes", "learn: a lot", "no request ID: none"])
def test_harmless_text_stays(text):
    assert Masker(OTHER_ACCOUNT).text(text) == text
    assert find_private(text, OTHER_ACCOUNT) == []


@pytest.mark.parametrize("text", [*PRIVATE, "arn:", "s3://", f"{ACCOUNT}{OTHER_ACCOUNT}", f"{UUID}{ACCOUNT}", f"{KEY_ID}{ACCOUNT}"])
def test_masked_text_always_passes_the_scan(text):
    assert find_private(text, ACCOUNT)
    masked = Masker(ACCOUNT).text(text)
    assert find_private(masked, ACCOUNT) == []
    assert Masker(ACCOUNT).text(masked) == masked


@pytest.mark.parametrize("value", [ACCOUNT, int(ACCOUNT), {ACCOUNT: 1}, OTHER_ACCOUNT, KEY_ID, MAIL, "s3://some-bucket/key"])
def test_evidence_with_private_text_is_refused(tmp_path, value):
    with pytest.raises(UnsafeEvidence) as refusal:
        write_evidence(tmp_path, "probe", {"x": value}, ACCOUNT)
    assert not any(private in str(refusal.value) for private in (ACCOUNT, OTHER_ACCOUNT, KEY_ID, "someone", "some-bucket"))
    assert list(tmp_path.iterdir()) == []


def test_evidence_is_never_overwritten(tmp_path):
    paths = [write_evidence(tmp_path / "evidence", "probe", {"run": run}, ACCOUNT) for run in (1, 2)]
    assert [p.name for p in paths] == ["probe.json", "probe-2.json"]
    assert paths[0].read_bytes() == b'{\n  "run": 1\n}\n'


def test_an_error_keeps_code_status_and_masked_message():
    error = Exception("not used")
    error.response = {"Error": {"Code": "AccessDenied", "Message": f"User arn:aws:iam::{ACCOUNT}:user/x may not"},
                      "ResponseMetadata": {"HTTPStatusCode": 403}}
    assert error_facts(error, Masker(ACCOUNT)) == {"code": "AccessDenied", "message": "User <arn> may not", "http_status": 403}
    assert error_facts(OSError(ACCOUNT), Masker(None)) == {"code": "OSError", "message": "<account>", "http_status": None}


def test_only_names_of_this_lab_are_kept():
    names = ["someone-elses-project", f"rl-ds-runs-{ACCOUNT}-eu-north-1", "/rl/ds/model/enabled", "my-rl-ds-copy"]
    assert own_names(names, Masker(ACCOUNT)) == {"count": 4, "ours": ["/rl/ds/model/enabled", "rl-ds-runs-<account>-eu-north-1"]}


# --- tools/mask.py -----------------------------------------------------------------------------------


@pytest.mark.parametrize("text", PRIVATE)
def test_the_mask_agrees_with_the_probe(text):
    assert root_mask.mask(text, ACCOUNT) == Masker(ACCOUNT).text(text)


@pytest.mark.parametrize("text", ["Plan: 3 to add, 1 to change, 0 to destroy.", f"task {TASK_ID}x", "provider hashicorp/aws v6.75.0"])
def test_the_mask_leaves_the_rest(text):
    assert root_mask.mask(text) == text


def run(text: str, account: str | None):
    env = {key: value for key, value in os.environ.items() if key != "MASK_ACCOUNT_ID"} | ({"MASK_ACCOUNT_ID": account} if account else {})
    return subprocess.run([sys.executable, str(MASK)], input=text, env=env, capture_output=True, text=True, encoding="utf-8")


def test_the_mask_command():
    assert run(f"a {ACCOUNT}\nno newline {ACCOUNT}", None).stdout == "a <account>\nno newline <account>"
    done = run("text", "12345")
    assert done.returncode == 2 and done.stdout == "" and "12345" not in done.stderr


def test_evidence_text_stays_json():
    assert json.loads(json.dumps({"m": Masker(ACCOUNT).text(PRIVATE[0])}))
