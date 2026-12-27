"""The committed stub set, the command line helpers and the leak test."""

import json
import re
import shutil
from pathlib import Path

import jsonschema
import pytest

from b19_stream import cli, core, dgp, generate, layout

BRIEF = Path(__file__).resolve().parents[1]
STUB = BRIEF / "fixtures" / "stub"
SCHEMA = BRIEF.parent / "brief-16" / "contracts" / "labsim-taskset-v1.schema.json"
TELLS = re.compile("|".join((*dgp.CLASSES, *dgp.DRIFT_TYPES, "unseen", "control_[ab]", "drift", "onset")))


def manifest_of(folder):
    return json.loads((folder / "manifest.json").read_bytes())


@pytest.fixture(scope="module")
def template(tmp_path_factory):
    """The committed stub, read from the working tree once (slow on a Windows mount). Never changed."""
    return Path(shutil.copytree(STUB, tmp_path_factory.mktemp("template") / "stub"))


@pytest.fixture
def copy(tmp_path, template):
    return Path(shutil.copytree(template, tmp_path / "stub"))


def rehash(folder):
    """Make the manifest consistent with the files again, as a careful forger would."""
    old = manifest_of(folder)
    core.write_manifest(folder, taskset_id=old["taskset_id"], family=old["family"], seed=old["seed"],
                        splits=old["splits"], generator_commit=old["generator_commit"],
                        frozen_at=old["frozen_at"])


def test_stub_rebuilds_to_the_committed_bytes():
    assert cli.check(STUB) == []
    manifest = manifest_of(STUB)
    assert manifest["n_tasks"] == 6800 and manifest["synthetic"] is True
    assert sum(f["rows"] for f in manifest["files"] if f["path"].endswith(".tasks.ndjson")) == 6800
    if SCHEMA.is_file():
        jsonschema.validate(manifest, json.loads(SCHEMA.read_text(encoding="utf-8")))


def test_validator_allows_missing_rows_only(copy):
    shutil.rmtree(copy / "data")
    assert core.validate_taskset(copy, allow_missing=("data/*",)) == []
    assert core.validate_taskset(copy) != []
    (copy / "injections.ndjson").unlink()
    assert core.validate_taskset(copy, allow_missing=("data/*",)) != []


def test_one_changed_character_fails(copy):
    path = copy / cli.data_names(layout.STUB_TASKSET_ID, 0)[0]
    data = path.read_bytes()
    path.write_bytes(data.replace(b'"variant_no":1', b'"variant_no":2', 1))
    assert cli.check(copy) != []
    rehash(copy)
    assert any("line 1, fields ['variant_no']" in e for e in cli.check(copy))


def test_swapped_streams_and_edited_onset_fail(copy):
    one, two = (copy / cli.data_names(layout.STUB_TASKSET_ID, s)[0] for s in (0, 1))
    a, b = one.read_bytes(), two.read_bytes()
    one.write_bytes(b)
    two.write_bytes(a)
    rehash(copy)
    assert cli.check(copy) != []
    one.write_bytes(a)
    two.write_bytes(b)
    path = copy / "injections.ndjson"
    path.write_bytes(path.read_bytes().replace(b'"onset_batch":5', b'"onset_batch":4', 1))
    rehash(copy)
    assert any(e.startswith("injections.ndjson") for e in cli.check(copy))


def test_another_seed_fails(monkeypatch, template):
    monkeypatch.setattr(layout, "ROOT_SEED", layout.ROOT_SEED + 1)
    assert cli.check(template) != []


def test_partial_build_and_jobs_give_the_same_bytes(tmp_path):
    listed = {f["path"]: f for f in manifest_of(STUB)["files"]}
    units = cli.partial_units(layout.STUB_TASKSET_ID, None, 1)
    for entry in cli.write_units(tmp_path / "one", layout.STUB_TASKSET_ID, units):
        assert entry == listed[entry["path"]]
    for entry in cli.write_units(tmp_path / "two", layout.STUB_TASKSET_ID, [None, 0], jobs=2):
        assert entry == listed[entry["path"]]


def test_stamp_keeps_the_taskset_hash(copy):
    before = manifest_of(copy)
    cli.stamp(copy, "a" * 40)
    after = manifest_of(copy)
    assert after["generator_commit"] == "a" * 40 and after["taskset_sha256"] == before["taskset_sha256"]
    with pytest.raises(ValueError):
        cli.stamp(copy, "abc")


def test_build_refuses_a_folder_with_files(copy):
    with pytest.raises(ValueError):
        cli.build(copy, layout.STUB_TASKSET_ID, "0" * 40, "2026-12-24T00:00:00Z")


def test_noise_table_runs_the_step_3_scorer():
    pytest.importorskip("b19_score.train_standin")
    pytest.importorskip("b19_monitor.canonical")
    [row] = cli.noise_table(grid=(0.80,), batches=10)
    assert row["of"] == 2000 and 0.12 < row["errors"] / row["of"] < 0.30


def leaks(texts):
    return [t for t in texts if TELLS.search(t)]


def test_nothing_the_system_reads_names_the_truth():
    names = [p.name for p in (STUB / "data").iterdir()]
    assert leaks([n.replace(".labels.", ".") for n in names]) == []
    times = []
    for s in (0, 1):
        tasks = core.read_ndjson(STUB / cli.data_names(layout.STUB_TASKSET_ID, s)[0])
        assert leaks([t[k] for t in tasks for k in ("task_id", "group_id", "summary", "service")]) == []
        times.append([t["ts"] for t in tasks])
    assert times[0] == times[1]
    words = [generate.signal_summary("api", [sign * 3.0] * 10, 5) for sign in (1, -1)]
    assert leaks(words + list(dgp.SIGNAL_WORDS)) == []
    assert leaks(["covariate_shift-03.tasks.ndjson"])  # the check itself must be able to fail
