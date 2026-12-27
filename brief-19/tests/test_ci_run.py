"""ci_run: only allowed fields of a `gh run view` output reach the record."""

import importlib.util
import io
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("b19_ci_run", ROOT / "tools" / "ci_run.py")
ci_run = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ci_run)

FAKE_ACCOUNT = "0" * 12  # built here, so that no scan finds a literal
SECRET = f"someone@example.com {FAKE_ACCOUNT}"


def view(**change):
    run = {"databaseId": 123, "headSha": "a" * 40, "conclusion": "success", "workflowName": "ci",
           "displayTitle": SECRET, "url": SECRET,
           "jobs": [{"name": "brief-19", "conclusion": "success", "url": SECRET, "steps": [SECRET]},
                    {"name": "guards", "conclusion": "failure"}]}
    run.update(change)
    return json.dumps(run).encode()


def test_only_allowed_fields_are_recorded(tmp_path, capsys):
    assert ci_run.main(root=tmp_path, stdin=io.BytesIO(b"\xef\xbb\xbf" + view())) == 0
    text = (tmp_path / ci_run.RECORD).read_bytes()
    assert b"\r" not in text and b"example" not in text and FAKE_ACCOUNT.encode() not in text
    assert json.loads(text) == {
        "schema": "b19-ci-run/v1", "workflow": "ci", "run": 123, "commit": "a" * 40, "conclusion": "success",
        "jobs": [{"name": "brief-19", "conclusion": "success"}, {"name": "guards", "conclusion": "failure"}]}
    assert "example" not in "".join(capsys.readouterr())


def test_a_file_is_read_and_an_existing_record_is_kept(tmp_path):
    source = tmp_path / "view.json"
    source.write_bytes(view(conclusion="failure"))
    assert ci_run.main([str(source)], root=tmp_path) == 0
    first = (tmp_path / ci_run.RECORD).read_bytes()
    assert ci_run.main(root=tmp_path, stdin=io.BytesIO(view())) == 1
    assert (tmp_path / ci_run.RECORD).read_bytes() == first


@pytest.mark.parametrize("data", [
    b"", b"[]", b"\xff", SECRET.encode(),
    view(workflowName="terraform"), view(databaseId=SECRET), view(headSha=SECRET), view(conclusion=""),
    view(jobs=[]), view(jobs=[{"name": SECRET, "conclusion": "success"}]),
    view(jobs=[{"name": f"x {FAKE_ACCOUNT}", "conclusion": "success"}]),
    view(jobs=[{"name": "x", "conclusion": SECRET}]), view(jobs=[{"name": "x"}]),
])
def test_bad_input_writes_nothing_and_is_not_repeated(tmp_path, capsys, data):
    assert ci_run.main(root=tmp_path, stdin=io.BytesIO(data)) == 1
    assert not (tmp_path / ci_run.RECORD).exists()
    printed = "".join(capsys.readouterr())
    assert "example" not in printed and FAKE_ACCOUNT not in printed


def test_missing_file_and_extra_argument(tmp_path):
    assert ci_run.main([str(tmp_path / "none.json")], root=tmp_path) == 1
    assert ci_run.main(["a", "b"], root=tmp_path) == 2
