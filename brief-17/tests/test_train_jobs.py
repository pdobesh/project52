"""Entry points of the jobs train and rebuild. Training itself is replaced by a fake."""
import json
import shutil
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE)]

from b17_data.canonical import dumps, sha256_hex  # noqa: E402
from b17_release.common import ReleaseError  # noqa: E402
from b17_train import jobs  # noqa: E402
from test_train import Store  # noqa: E402

ROOT = HERE.parent
ROWS = [{"group_id": f"g{g:02d}", "label_observed": "abc"[g % 3], "n": (g, v)}
        for g in range(40) for v in range(2)]


def test_drill_models_change_only_the_train_split():
    shuffled = [jobs.shuffled_labels(i)(ROWS) for i in range(4)]
    for rows in shuffled:
        assert [r["n"] for r in rows] == [r["n"] for r in ROWS]
        assert sorted(r["label_observed"] for r in rows) == sorted(r["label_observed"] for r in ROWS)
        assert rows != ROWS
    subsets = [{r["group_id"] for r in jobs.group_subset(i)(ROWS)} for i in range(4)]
    assert [len(s) for s in subsets] == [38] * 4
    assert len({frozenset(s) for s in subsets}) == 4
    assert jobs.shuffled_labels(0)(ROWS) == shuffled[0]
    groups = [group for group, _, _ in jobs.model_specs("drill")]
    assert groups == ["silent"] * 4 + ["good"] * 4
    assert jobs.model_specs("release") == [("artefacts", None, None)]


def fake_train(calls):
    def run(snapshot_dir, out_dir, commit, lock_path, taskset_dir, transform=None, variant=None):
        assert (snapshot_dir / "manifest.json").is_file()
        calls.append(variant)
        out = Path(out_dir)
        out.mkdir(parents=True)
        model, oof = f"model {variant}".encode(), b"{}\n"
        manifest = {
            "model_id": "triage-clf", "artefact_sha256": sha256_hex(model),
            "canonical_sha256": "a" * 64, "snapshot_id": "b" * 16, "git_commit": commit,
            "created_at": "2027-01-12T10:00:00Z", "attestation_sha256": "0" * 64,
            "files": [{"path": f"oof-{sha256_hex(oof)}.ndjson"}],
            "metrics": {"oof_correct": 1, "oof_n": 2, "rules_correct": 1, "rules_n": 2}}
        (out / "model.onnx").write_bytes(model)
        (out / "oof.ndjson").write_bytes(oof)
        (out / "manifest.json").write_text(dumps(manifest), encoding="utf-8")
        return manifest
    return run


def test_train_seal_publish_demo(tmp_path):
    work, calls = tmp_path / "work", []
    work.mkdir()
    for name in ("model", "manifest"):
        (tmp_path / f"{name}.jsonl").write_bytes(name.encode())
    env = {"MODE": "demo", "GITHUB_SHA": "c" * 40, "REGISTRY_BUCKET": "reg",
           "MODEL_BUNDLE": str(tmp_path / "model.jsonl"),
           "MANIFEST_BUNDLE": str(tmp_path / "manifest.jsonl"),
           "GITHUB_OUTPUT": str(tmp_path / "out.txt")}
    jobs.cmd_train(env, work, run=fake_train(calls))
    jobs.cmd_seal(env, work)
    store = Store()
    found = jobs.cmd_publish(env, work, store, store)
    assert calls == [None] and len(found["artefacts"]) == 1
    assert any(key.startswith("snapshots/") for key in store.objects)
    line = (tmp_path / "out.txt").read_text(encoding="utf-8")
    assert json.loads(line.removeprefix("train_output=")) == found


@pytest.mark.parametrize("mode", ["release", "drill"])
def test_no_release_or_drill_training_without_the_frozen_set(tmp_path, mode):
    # triage-v1 is not pinned in config/tasksets.lock.json of this copy.
    root = tmp_path / "brief"
    (root / "config").mkdir(parents=True)
    (root / "config" / "tasksets.lock.json").write_text("{}", encoding="utf-8")
    shutil.copytree(ROOT / "plan", root / "plan")
    with pytest.raises(ReleaseError, match="not pinned"):
        jobs.cmd_train({"MODE": mode, "GITHUB_SHA": "c" * 40}, tmp_path, root, fake_train([]))


def test_rebuild_reports_hashes_and_cpu(tmp_path, monkeypatch):
    monkeypatch.setattr(jobs, "check_frozen", lambda mode, root: None)
    lock = json.loads((ROOT / "config" / "tasksets.lock.json").read_text(encoding="utf-8"))
    monkeypatch.setattr(jobs.inputs, "lock_entry", lambda root, name: lock["triage-stub"])
    result = jobs.cmd_rebuild({"GITHUB_SHA": "c" * 40}, tmp_path, run=fake_train([]))
    assert set(result) == {"canonical_sha256", "artefact_sha256", "cpu"} and result["cpu"]
    cpuinfo = tmp_path / "cpuinfo"
    cpuinfo.write_text("model name\t: Test CPU\n", encoding="utf-8")
    assert jobs.cpu_name(cpuinfo) == "Test CPU"
