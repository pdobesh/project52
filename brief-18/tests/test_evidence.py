"""The tools that write evidence files from live checks, on made-up input: no AWS, no labels."""

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

import pytest

from holdout import custody, save_score
from holdout.score import Paths
from ops import read_budget, replay


class Table:
    def __init__(self, item=None, error=None):
        self.item, self.error, self.calls = item, error, []

    def get_item(self, **request):
        self.calls.append(request)
        if self.error:
            raise self.error
        return {"Item": self.item} if self.item else {}


def test_budget_is_read_and_saved(tmp_path):
    table, out = Table({"calls": {"N": "1610"}}), tmp_path / "detail" / "b18-budget.json"
    now = datetime(2027, 2, 1, 10, 0, tzinfo=timezone.utc)
    assert read_budget.main(["--out", str(out)], client=table, now=now) == 0
    assert json.loads(out.read_bytes()) == {"calls": 1610, "read_at": "2027-02-01T10:00:00Z"}
    assert table.calls == [{"TableName": "rl-ds-budget", "Key": {"budget_id": {"S": "brief-18"}},
                            "ConsistentRead": True}]


@pytest.mark.parametrize("table", [Table(), Table({"other": {"N": "1"}}), Table(error=RuntimeError("secret text"))])
def test_budget_without_a_count_writes_nothing(tmp_path, capsys, table):
    out = tmp_path / "b18-budget.json"
    assert read_budget.main(["--out", str(out)], client=table) == 1
    assert not out.exists() and "secret text" not in capsys.readouterr().err


def test_digest_report_keeps_listed_fields_only():
    report = replay.digest_report({"decision": "escalate", "request_sha256": "x", "extra": "arn"})
    assert report["escalated"] is True and set(report["record"]) == set(replay.DIGEST_FIELDS)
    assert replay.digest_report({"decision": "automate"})["escalated"] is False


SCORE = b'{\n  "artefact_sha256": "' + b"a" * 64 + b'",\n  "policy": {\n    "errors_k": 0\n  }\n}\n'


def job_log(body=SCORE, digest=None):
    digest = digest or hashlib.sha256(SCORE).hexdigest()
    lines = ["holdout: stage=read", *body.decode().splitlines(),
             f"holdout: stage=publish status=done sha256={digest}"]
    return "".join(f"score\tscore the holdout once\t2027-02-01T10:00:00.1234567Z {line}\n" for line in lines)


def test_the_score_is_saved_from_the_log(tmp_path):
    log, out = tmp_path / "job.log", tmp_path / "holdout-score-v1.json"
    log.write_text(job_log(), encoding="utf-8")
    assert save_score.main([str(log), "--out", str(out)]) == 0
    assert out.read_bytes() == SCORE
    out.write_bytes(b"other\n")
    assert save_score.main([str(log), "--out", str(out)]) == 1
    assert out.read_bytes() == b"other\n"


@pytest.mark.parametrize("log", [job_log(SCORE.replace(b"0", b"1")), "no score here\n"])
def test_a_changed_score_is_not_saved(tmp_path, log):
    (tmp_path / "job.log").write_text(log, encoding="utf-8")
    assert save_score.main([str(tmp_path / "job.log"), "--out", str(tmp_path / "out.json")]) == 1
    assert not (tmp_path / "out.json").exists()


TASK = "50b94e51fabf4f25"


def custody_run(tmp_path, second=custody.REFUSAL, named="denied_by_bucket_policy", roles=custody.ROLES, log="done"):
    taskset = tmp_path / "set"
    taskset.mkdir()
    (taskset / "manifest.json").write_text(json.dumps({"holdout_labels_sha256": "0" * 64}), encoding="utf-8")
    (taskset / "tasks.holdout.ndjson").write_text(json.dumps({"task_id": TASK}) + "\n", encoding="utf-8")
    (tmp_path / "score.json").write_bytes(SCORE)
    (tmp_path / "second.log").write_text(second + "\n", encoding="utf-8")
    (tmp_path / "first.log").write_text(log + "\n", encoding="utf-8")
    arguments = ["--second-start", str(tmp_path / "second.log"), "--scan", str(tmp_path / "first.log"),
                 "--score", str(tmp_path / "score.json"), "--out", str(tmp_path / "custody.json")]
    for role in roles:
        row = {"role": role, "current_version": "denied_by_bucket_policy", "named_version": named, "key": "k"}
        (tmp_path / f"{role}.txt").write_text(json.dumps(row) + "\n", encoding="utf-8")
        arguments += ["--denied", str(tmp_path / f"{role}.txt")]
    code = custody.main(arguments, Paths(taskset=taskset))
    path = tmp_path / "custody.json"
    return code, json.loads(path.read_bytes()) if path.exists() else None


def test_custody_record(tmp_path):
    code, record = custody_run(tmp_path)
    assert code == 0 and record["second_start"]["refused"] is True
    assert [read["role"] for read in record["denied_reads"]] == list(custody.ROLES)
    assert record["leak_scan"] == {"files": 3, "findings": []}
    assert record["score_sha256"] == hashlib.sha256(SCORE).hexdigest()


@pytest.mark.parametrize("change", [{"second": "it ran"}, {"named": "read_went_through"}, {"log": f"task {TASK}"}])
def test_custody_records_a_failed_check(tmp_path, change):
    code, record = custody_run(tmp_path, **change)
    assert code == 1 and record is not None
    assert TASK not in json.dumps(record)


def test_custody_needs_both_roles(tmp_path):
    assert custody_run(tmp_path, roles=custody.ROLES[:1]) == (2, None)
