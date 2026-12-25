"""Masking and the gate. The 12-digit test number is built at run time, never stored."""

import gzip
import subprocess
import sys
from pathlib import Path

from tools.mask_evidence import gate, is_pickle, mask

TOOL = Path(__file__).resolve().parents[1] / "tools" / "mask_evidence.py"
ACCT = "1234" * 3


def test_arn_bucket_and_error_message():
    cases = {
        f"arn:aws:lambda:eu-north-1:{ACCT}:function:rl-ds-model": "arn:aws:lambda:eu-north-1:<ACCT>:function:rl-ds-model",
        f"rl-ds-models-{ACCT}-eu-north-1": "rl-ds-models-<ACCT>-eu-north-1",
        f"User: arn:aws:sts::{ACCT}:assumed-role/x is not authorized. Account {ACCT}.": (
            "User: arn:aws:sts::<ACCT>:assumed-role/x is not authorized. Account <ACCT>."
        ),
        f'{{"m":"a\\n{ACCT}","u":"arn%3A{ACCT}"}}': '{"m":"a\\n<ACCT>","u":"arn%3A<ACCT>"}',
    }
    for raw, expected in cases.items():
        assert mask(raw) == expected


def test_hyphenated_form_and_report(tmp_path):
    spaced = "-".join(["1234"] * 3)
    assert mask(f"Account ID: {spaced}.") == "Account ID: <ACCT>."
    assert mask(f"ab-{spaced}") == f"ab-{spaced}"
    report = tmp_path / "out" / "mask.json"
    (tmp_path / "root").mkdir()
    done = subprocess.run([sys.executable, str(TOOL), "--gate", str(tmp_path / "root"), "--report", str(report)])
    assert done.returncode == 0 and b'"findings": 0' in report.read_bytes()


def test_hashes_times_and_numbers_stay():
    for text in (
        "ab" + ACCT + "cd",
        ACCT + "9",
        "0." + ACCT,
        "2027-01-12T10:20:31Z b17-20270112T101500Z-1a2b3c4d",
        "9c1f0e7a-2b3d-4c5e-8f90-" + ACCT,
    ):
        assert mask(text) == text


def test_stdin_filter():
    done = subprocess.run(
        [sys.executable, str(TOOL)], input=f"acct {ACCT}\n".encode(), capture_output=True, check=True
    )
    assert done.stdout == b"acct <ACCT>\n"


def test_gate_passes_clean_folder(tmp_path):
    (tmp_path / "a.py").write_text("import json\n", encoding="utf-8")
    (tmp_path / "b.md").write_text("Account <ACCT>.\n", encoding="utf-8")
    assert gate(tmp_path) == []


def test_gate_rejects_each_defect_without_printing_it(tmp_path):
    (tmp_path / "event.json").write_text(f'{{"account":"{ACCT}"}}', encoding="utf-8")
    # A protocol 4 pickle of None, under an innocent name.
    (tmp_path / "model.onnx").write_bytes(b"\x80\x04N.")
    (tmp_path / "bad.py").write_text("from joblib import load\n", encoding="utf-8")
    (tmp_path / "bad2.py").write_text("__import__('pickle')\n", encoding="utf-8")
    problems = gate(tmp_path)
    assert len(problems) == 4
    assert not any(ACCT in p for p in problems)


def test_pickle_by_content():
    assert is_pickle(b"(lp0\nI1\na.")  # protocol 0
    assert is_pickle(gzip.compress(b"\x80\x04N."))
    assert not is_pickle(b"# Title\n\nSome text.")
    assert not is_pickle(b'{"a": 1}')
