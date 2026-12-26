"""A quota with twelve digits must not stop the evidence file, and an account ID still must not get in."""

import json

import pytest

from probe_ds import masked
from probe_safety import Masker, UnsafeEvidence, write_evidence

ACCOUNT = "1" * 12  # not an account: made up


def test_a_quota_of_twelve_digits_is_written(tmp_path):
    record = masked({"tokens": 144_000_000_000.0, "bytes": 123_456_789_012, "small": 1000, "on": True}, Masker(ACCOUNT))
    saved = json.loads(write_evidence(tmp_path, "wave-1", record, ACCOUNT).read_text(encoding="utf-8"))
    assert saved == {"tokens": "144,000,000,000.0", "bytes": "123,456,789,012", "small": 1000, "on": True}


def test_the_account_as_a_number_is_masked():
    assert masked({"owner": int(ACCOUNT)}, Masker(ACCOUNT)) == {"owner": "<account>"}


def test_an_unmasked_number_is_still_refused(tmp_path):
    with pytest.raises(UnsafeEvidence):
        write_evidence(tmp_path, "wave-1", {"owner": int(ACCOUNT)}, ACCOUNT)
