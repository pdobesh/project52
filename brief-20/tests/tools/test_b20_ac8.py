"""AC8 on made-up manifests: it passes only on a complete run, never on missing evidence."""

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "tools")]

import check_ac8

from b20_exec import manifest as manifests

RUN = "b20-20270101T000000Z-0123abcd"
OTHER = "b20-20270102T000000Z-0123abcd"
IDS = ["00000000000000a1", "00000000000000a2"]
SHA = "a" * 64


def make(exec_id, run_id=RUN, backend="lambda", model_id="amazon.nova-lite-v1:0"):
    table = {"name": "t", "table_set_id": "0" * 16, "source_sha256": SHA, "sha256": SHA, "bytes": 1,
             "rows": 1, "relation": "none"}
    return manifests.build(
        exec_id=exec_id, run_id=run_id, question_id="1" * 16, backend=backend, package_sha256=SHA,
        python_version="3.12.1", model_id=model_id, prompt_sha256=SHA if model_id else None,
        contract_sha256=SHA, executor_contract_sha256=SHA, code_sha256=SHA, inputs=[table], seeds=[1],
        duration_ms=1, peak_memory_mb=1.0, exit_status="ok", stdout="", stdout_truncated=False,
        result_vars={"x": 1}, run_log=None, replay_ok=None)


def put(folder: Path, item: dict, name=None):
    target = folder / (name or item["exec_id"])
    target.mkdir(parents=True)
    (target / "manifest.json").write_text(json.dumps(item), encoding="utf-8")


def record(exec_ids=IDS, run_id=RUN, trial=1, **extra):
    return {"run_id": run_id, "task_id": "1" * 16, "trial_no": trial, "exec_ids": list(exec_ids), **extra}


@pytest.fixture
def run(tmp_path):
    exec_dir, side = tmp_path / "exec", tmp_path / "side"
    for exec_id in IDS:
        put(exec_dir, make(exec_id))
    side.mkdir()
    (side / "one.json").write_text(json.dumps(record()), encoding="utf-8")
    return exec_dir, side


def status(exec_dir, side, planned=1):
    return check_ac8.check(RUN, exec_dir, [side], planned)


def test_a_complete_run_is_met(run):
    result = status(*run)
    assert (result["status"], result["reasons"]) == ("met", [])
    assert result["manifests_of_run"] == result["executions_named"] == 2


def test_the_detail_file_serves_as_records(run, tmp_path):
    path = tmp_path / "detail.ndjson"
    path.write_text(json.dumps(record()) + "\n", encoding="utf-8")
    assert status(run[0], path)["status"] == "met"


@pytest.mark.parametrize("create", [False, True])
def test_no_manifest_is_not_run(tmp_path, create):
    if create:
        (tmp_path / "exec").mkdir()
        (tmp_path / "side").mkdir()
    assert status(tmp_path / "exec", tmp_path / "side", planned=0)["status"] == "not run"


@pytest.mark.parametrize("run_id", [RUN, OTHER])
def test_a_planted_local_program_of_a_model_is_found(run, run_id):
    """The schema refuses such a manifest, so it is planted by hand. Also one of another run counts."""
    item = make("00000000000000a3", run_id=run_id)
    item["backend"] = "local"
    put(run[0], item)
    result = status(*run)
    assert result["status"] == "not met" and result["manifests_of_a_model_on_local"] == 1


def test_a_local_manifest_of_the_run_without_a_model_does_not_pass(run):
    put(run[0], make("00000000000000a3", backend="local", model_id=None))
    result = status(*run)
    assert result["status"] == "not met" and result["manifests_of_run_on_local"] == 1


def test_a_script_of_another_run_on_local_is_allowed(run):
    put(run[0], make("00000000000000a3", run_id=OTHER, backend="local", model_id=None))
    assert status(*run)["status"] == "met"


def test_a_missing_manifest_is_not_met(run):
    (run[0] / IDS[1] / "manifest.json").unlink()
    result = status(*run)
    assert result["status"] == "not met"
    assert result["executions_named_without_manifest"] == result["folders_without_manifest"] == 1


@pytest.mark.parametrize("text", ["", "{", "[]", "{}"])
def test_an_unreadable_manifest_is_not_met(run, text):
    (run[0] / "00000000000000a3").mkdir()
    (run[0] / "00000000000000a3" / "manifest.json").write_text(text, encoding="utf-8")
    result = status(*run)
    assert result["status"] == "not met" and result["manifests_invalid"] == 1


def test_a_manifest_in_a_wrong_folder_is_not_met(run):
    put(run[0], make(IDS[0]), name="00000000000000a3")
    assert status(*run)["status"] == "not met"


def test_missing_attempts_are_not_met(run):
    result = status(*run, planned=2)
    assert result["status"] == "not met" and result["reasons"] == ["records of 1 of 2 attempts"]


@pytest.mark.parametrize("content", [
    None,
    record(run_id=OTHER),
    record(discarded="ModelCallError"),
    record(exec_ids=[]),
    {"run_id": RUN},
    [],
])
def test_records_that_show_nothing_are_not_met(run, content):
    path = run[1] / "one.json"
    if content is None:
        path.unlink()
    else:
        path.write_text(json.dumps(content), encoding="utf-8")
    assert status(*run)["status"] == "not met"


def test_another_run_id_is_not_met(run):
    result = check_ac8.check(OTHER, run[0], [run[1]], 1)
    assert result["status"] == "not met" and result["manifests_of_run"] == 0


def test_the_command_writes_counts_and_exits_by_status(run, tmp_path, capsys, monkeypatch):
    monkeypatch.setattr(check_ac8, "planned_attempts", lambda: 1)
    out = tmp_path / "out" / "ac8.json"
    argv = ["--run-id", RUN, "--exec", str(run[0]), "--records", str(run[1]), "--out", str(out)]
    assert check_ac8.main(argv) == 0
    assert json.loads(out.read_text(encoding="utf-8"))["status"] == "met"
    assert capsys.readouterr().out.rstrip().endswith("AC8: met")
    argv[3] = str(tmp_path / "nothing")
    assert check_ac8.main(argv) == 3
    assert "AC8: not run" in capsys.readouterr().out


def test_the_planned_attempts_are_those_of_the_contrast():
    assert check_ac8.planned_attempts() == 300
