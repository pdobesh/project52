import json
import math

import numpy as np
import pytest

from labsim import core

FROZEN = "2026-12-24T00:00:00Z"
COMMIT = "0" * 40


def make_set(folder, **changes):
    folder.mkdir(parents=True, exist_ok=True)
    tasks = [{"task_id": core.task_id("demo-v1", i), "group_id": core.group_id("demo-v1", i // 2),
              "split": "train" if i < 4 else "test"} for i in range(6)]
    core.write_ndjson(folder / "tasks.ndjson", tasks)
    core.write_ndjson(folder / "labels.ndjson", [{"task_id": t["task_id"], "v": 1.0} for t in tasks])
    (folder / "dgp.yaml").write_bytes(b"a: 1\n")
    arguments = {"taskset_id": "demo-v1", "family": "analysis", "seed": 20270101,
                 "splits": {"train": 4, "test": 2}, "generator_commit": COMMIT, "frozen_at": FROZEN}
    return core.write_manifest(folder, **{**arguments, **changes})


def test_check_values_of_the_seed_rule():
    assert core.seed_for(20270101, "triage", "triage-v1", "group", "0") == 6206899187888021546
    value = core.rng_for(20270101, "triage", "triage-v1", "group", 0).standard_normal()
    assert f"{value:.6f}" == "0.623733"


def test_ids_follow_the_interface():
    assert core.group_id("triage-v1", 0) != core.task_id("triage-v1", 0)
    assert core.HEX16.fullmatch(core.task_id("triage-v1", 0))
    assert core.HEX16.fullmatch(core.group_id("triage-v1", 0))


def test_line_format():
    row = {"b": 1, "a": 0.42, "c": [np.float64(-0.0), np.int64(3), True, None], "d": {"z": 1e-9, "y": "ě"}}
    assert core.dumps_line(row) == '{"a":0.420000,"b":1,"c":[0.000000,3,true,null],"d":{"y":"ě","z":0.000000}}'
    assert json.loads(core.dumps_line(row))["b"] == 1


@pytest.mark.parametrize("value", [math.nan, math.inf])
def test_a_number_that_is_not_finite_is_refused(value):
    with pytest.raises(ValueError):
        core.dumps_line({"a": value})


def test_unknown_types_are_refused():
    with pytest.raises(TypeError):
        core.dumps_line({"a": object()})


def test_ndjson_round_trip_with_lf(tmp_path):
    rows = [{"a": 0.5}, {"a": 1.5, "b": "x"}]
    core.write_ndjson(tmp_path / "r.ndjson", rows)
    assert (tmp_path / "r.ndjson").read_bytes() == b'{"a":0.500000}\n{"a":1.500000,"b":"x"}\n'
    assert core.read_ndjson(tmp_path / "r.ndjson") == rows


def test_a_written_set_is_valid(tmp_path):
    manifest = make_set(tmp_path / "s")
    assert core.validate_taskset(tmp_path / "s") == []
    assert manifest["taskset_sha256"] == core.sha256_file(tmp_path / "s" / core.SUMS)
    sums = (tmp_path / "s" / core.SUMS).read_text().splitlines()
    assert [line.split("  ")[1] for line in sums] == ["dgp.yaml", "labels.ndjson", "tasks.ndjson"]


def test_files_in_a_subfolder_are_listed(tmp_path):
    (tmp_path / "s" / "data").mkdir(parents=True)
    core.write_ndjson(tmp_path / "s" / "data" / "runs.ndjson", [{"a": 1}] * 3)
    manifest = make_set(tmp_path / "s")
    assert {f["path"]: f["rows"] for f in manifest["files"]}["data/runs.ndjson"] == 3
    assert core.validate_taskset(tmp_path / "s") == []


def test_a_missing_file_only_with_a_pattern(tmp_path):
    (tmp_path / "s" / "data").mkdir(parents=True)
    core.write_ndjson(tmp_path / "s" / "data" / "runs.ndjson", [{"a": 1}])
    make_set(tmp_path / "s")
    (tmp_path / "s" / "data" / "runs.ndjson").unlink()
    assert core.validate_taskset(tmp_path / "s", allow_missing=("data/*",)) == []
    assert core.validate_taskset(tmp_path / "s") == ["data/runs.ndjson: missing"]


def _change_a_byte(folder):
    path = folder / "tasks.ndjson"
    path.write_bytes(path.read_bytes().replace(b"train", b"trail", 1))


def _extra_file(folder):
    (folder / "note.txt").write_text("x")


def _crlf(folder):
    path = folder / "labels.ndjson"
    path.write_bytes(path.read_bytes().replace(b"\n", b"\r\n"))


def _sums(folder):
    (folder / core.SUMS).write_text("")


def _schema(folder):
    path = folder / core.MANIFEST
    path.write_text(json.dumps({**json.loads(path.read_text()), "extra": 1}))


def _no_manifest(folder):
    (folder / core.MANIFEST).unlink()


@pytest.mark.parametrize("damage, text", [
    (_change_a_byte, "tasks.ndjson: SHA-256 differs"), (_extra_file, "note.txt: not listed"),
    (_crlf, "labels.ndjson: SHA-256 differs"), (_sums, "SHA256SUMS: differs"),
    (_schema, "extra"), (_no_manifest, "manifest.json: missing"),
])
def test_damage_is_found(tmp_path, damage, text):
    make_set(tmp_path / "s")
    damage(tmp_path / "s")
    assert any(text in error for error in core.validate_taskset(tmp_path / "s"))


def test_wrong_split_counts_are_found(tmp_path):
    make_set(tmp_path / "s", splits={"train": 5, "test": 1})
    assert "tasks: the split counts differ from the manifest" in core.validate_taskset(tmp_path / "s")


def test_a_group_in_two_splits_is_found(tmp_path):
    make_set(tmp_path / "s")
    rows = core.read_ndjson(tmp_path / "s" / "tasks.ndjson")
    rows[4]["group_id"] = rows[0]["group_id"]
    core.write_ndjson(tmp_path / "s" / "tasks.ndjson", rows)
    core.write_manifest(tmp_path / "s", taskset_id="demo-v1", family="analysis", seed=1,
                        splits={"train": 4, "test": 2}, generator_commit=COMMIT, frozen_at=FROZEN)
    assert core.validate_taskset(tmp_path / "s") == ["tasks: a group is in more than one split"]


def test_holdout_labels_in_the_folder_are_refused(tmp_path):
    make_set(tmp_path / "s")
    (tmp_path / "s" / core.HOLDOUT_LABELS).write_text("{}\n")
    with pytest.raises(ValueError):
        make_set(tmp_path / "s")
