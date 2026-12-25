"""Checks of the stub task sets. Numbers from a stub are not results."""

import hashlib
import json
import sys
from collections import Counter
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import make_stub as ms  # noqa: E402

BRIEF = Path(__file__).resolve().parent.parent
FIXTURES = BRIEF / "tests" / "fixtures"
SIZES = {"triage-stub": {"train": 36, "calibration": 12, "test": 12},
         "triage-llm-stub": {"development": 8, "calibration": 4, "test": 8}}
XF = [f"x_{i:02d}" for i in range(1, 11)] + [f"f_{i:02d}" for i in range(1, 7)]
TASK_KEYS = {"task_id", "group_id", "variant_no", "split", "service", "ts", "summary", *XF}
LABEL_KEYS = {"task_id", "fault_class", "difficulty", "confuser_class", "ambiguous",
              "label_observed", "bayes_p"}


def sha(data):
    return hashlib.sha256(data).hexdigest()


def rows(taskset_id, name):
    text = (FIXTURES / taskset_id / name).read_text(encoding="utf-8")
    return [json.loads(line) for line in text.splitlines()]


def test_seed_rule():
    assert ms.seed_for(20270101, "triage", "triage-v1", "group", "0") == 6206899187888021546


def test_numpy_check_value():
    np = pytest.importorskip("numpy")
    seed = ms.seed_for(20270101, "triage", "triage-v1", "group", "0")
    assert round(float(np.random.Generator(np.random.PCG64(seed)).standard_normal()), 6) == 0.623733


def test_rebuild_gives_the_committed_bytes(tmp_path):
    for taskset_id in SIZES:
        manifest = json.loads((FIXTURES / taskset_id / "manifest.json").read_bytes())
        files = ms.build_taskset(taskset_id, manifest["generator_commit"], manifest["frozen_at"])
        assert sorted(files) == sorted(p.name for p in (FIXTURES / taskset_id).iterdir())
        for name, data in files.items():
            assert (FIXTURES / taskset_id / name).read_bytes() == data, name
            assert b"\r" not in data


@pytest.mark.parametrize("taskset_id", SIZES)
def test_manifest_sums_and_lock(taskset_id):
    folder = FIXTURES / taskset_id
    manifest = json.loads((folder / "manifest.json").read_bytes())
    assert manifest["schema"] == "labsim-taskset/v1"
    assert manifest["family"] == "triage" and manifest["synthetic"] is True
    assert manifest["splits"] == SIZES[taskset_id]
    assert manifest["n_tasks"] == sum(SIZES[taskset_id].values())
    for entry in manifest["files"]:
        data = (folder / entry["path"]).read_bytes()
        assert (entry["sha256"], entry["bytes"]) == (sha(data), len(data))
    sums = (folder / "SHA256SUMS").read_bytes()
    assert sums.decode() == "".join(f"{e['sha256']}  {e['path']}\n" for e in manifest["files"])
    assert manifest["taskset_sha256"] == sha(sums)
    lock = json.loads((BRIEF / "config" / "tasksets.lock.json").read_bytes())
    assert lock[taskset_id] == {"path": f"tests/fixtures/{taskset_id}", "taskset_sha256": sha(sums)}


@pytest.mark.parametrize("taskset_id", SIZES)
def test_task_and_label_lines(taskset_id):
    tasks, labels = rows(taskset_id, "tasks.ndjson"), rows(taskset_id, "labels.ndjson")
    assert Counter(t["split"] for t in tasks) == SIZES[taskset_id]
    assert [t["task_id"] for t in tasks] == [l["task_id"] for l in labels]
    assert len({t["task_id"] for t in tasks}) == len(tasks)
    groups = {}
    for i, task in enumerate(tasks):
        assert set(task) == TASK_KEYS
        assert task["task_id"] == sha(f"{taskset_id}/task/{i}".encode())[:16]
        assert task["ts"].endswith("Z")
        assert not any(c in task["summary"] for c in ms.CLASSES)
        groups.setdefault(task["group_id"], set()).add(task["split"])
    assert all(len(splits) == 1 for splits in groups.values())
    for label in labels:
        assert set(label) == LABEL_KEYS
        assert label["fault_class"] in ms.CLASSES and label["confuser_class"] in ms.CLASSES
        assert label["confuser_class"] != label["fault_class"]
        assert 0 <= label["difficulty"] <= 1 and 0 <= label["bayes_p"] <= 1


def test_every_class_is_in_train():
    train = {t["task_id"] for t in rows("triage-stub", "tasks.ndjson") if t["split"] == "train"}
    labels = rows("triage-stub", "labels.ndjson")
    assert {l["fault_class"] for l in labels if l["task_id"] in train} == set(ms.CLASSES)


def test_recorded_responses_cover_the_cases():
    tasks = rows("triage-llm-stub", "tasks.ndjson")
    truth = {l["task_id"]: l["fault_class"] for l in rows("triage-llm-stub", "labels.ndjson")}
    answers = {}
    for row in rows("triage-llm-stub", "responses.ndjson"):
        content = row["response"]["output"]["message"]["content"]
        tool = next((c["toolUse"] for c in content if "toolUse" in c), None)
        answers.setdefault(row["task_id"], []).append(tool and tool["input"]["fault_class"])
    test_ids = [t["task_id"] for t in tasks if t["split"] == "test"]
    correct = [sum(a == truth[i] for a in answers[i]) for i in test_ids]
    assert sum(len(answers[i]) for i in test_ids) == 24
    assert correct[:5] == [3, 0, 0, 0, 2]
    assert all(a not in ms.CLASSES and a is not None for a in answers[test_ids[2]])
    assert answers[test_ids[3]] == [None, None, None]
