"""The stub is what its generator writes, follows the shared shapes and holds the cases the other tests need."""

import hashlib
import json
import re
import shutil
from pathlib import Path

import pytest

import conftest
from tools import make_stub

ROOT = Path(__file__).resolve().parents[1]
STUB = make_stub.STUB
SCHEMA = ROOT.parent / "brief-16" / "contracts" / "predictions-v1.schema.json"

TASK_FIELDS = (
    {"task_id", "group_id", "variant_no", "split", "service", "ts", "summary"}
    | {f"x_{i:02d}" for i in range(1, 11)} | {f"f_{i:02d}" for i in range(1, 7)}
)
LABEL_FIELDS = {"task_id", "fault_class", "difficulty", "confuser_class", "ambiguous", "label_observed", "bayes_p"}


def rows(name):
    return [json.loads(line) for line in (STUB / name).read_text(encoding="utf-8").splitlines()]


def sha256(name):
    return hashlib.sha256((STUB / name).read_bytes()).hexdigest()


# The generator

def test_seed_rule():
    seed = make_stub.seed_for(20270101, "triage", "triage-v1", "group", "0")
    assert seed == 6206899187888021546
    first = make_stub.np.random.Generator(make_stub.np.random.PCG64(seed)).standard_normal()
    assert round(float(first), 6) == 0.623733
    assert make_stub.seed_for(20270101, "triage", "triage-v1", "group", "1") != seed


def test_the_stub_is_what_the_generator_writes():
    assert make_stub.differences() == []


def test_a_changed_or_unknown_file_is_found(tmp_path):
    copy = tmp_path / "stub"
    shutil.copytree(STUB, copy)
    tasks = copy / "tasks.ndjson"
    tasks.write_bytes(tasks.read_bytes().replace(b"0", b"1", 1))
    (copy / "extra.ndjson").write_bytes(b"")
    assert make_stub.differences(copy) == ["extra.ndjson", "tasks.ndjson"]


def test_hash_list():
    listed = {}
    for line in (STUB / "SHA256SUMS").read_text(encoding="utf-8").splitlines():
        digest, name = line.split("  ")
        listed[name] = digest
    assert set(listed) == {"tasks.ndjson", "labels.ndjson", "llm_tasks.ndjson", "llm_labels.ndjson",
                           "golden-ids.txt", "model-stub.json"}
    assert all(sha256(name) == digest for name, digest in listed.items())


# Shapes

@pytest.mark.parametrize("tasks_name, labels_name, splits", [
    ("tasks.ndjson", "labels.ndjson", {"calibration": 48, "test": 12}),
    ("llm_tasks.ndjson", "llm_labels.ndjson", {"calibration": 10, "test": 10}),
])
def test_tasks_and_labels(tasks_name, labels_name, splits):
    tasks, labels = rows(tasks_name), rows(labels_name)
    assert all(set(t) == TASK_FIELDS for t in tasks) and all(set(r) == LABEL_FIELDS for r in labels)
    ids = [t["task_id"] for t in tasks]
    assert ids == sorted(set(ids)) == [r["task_id"] for r in labels]
    assert len({t["group_id"] for t in tasks}) == len(tasks)
    assert all(re.fullmatch(r"[0-9a-f]{16}", i) for i in ids)
    assert {s: sum(t["split"] == s for t in tasks) for s in {t["split"] for t in tasks}} == splits
    assert {r["fault_class"] for r in labels} == set(make_stub.CLASSES)


def test_predictions_follow_the_schema():
    if not SCHEMA.is_file():
        pytest.skip("brief-16/contracts is not there")
    import jsonschema

    check = jsonschema.Draft202012Validator(json.loads(SCHEMA.read_text(encoding="utf-8")))
    lines = rows("predictions.ndjson")
    assert not any(list(check.iter_errors(line)) for line in lines)
    assert list(check.iter_errors({**lines[0], "label_observed": "queue_lag"}))
    assert list(check.iter_errors({k: v for k, v in lines[0].items() if k != "trial_no"}))


def test_predictions_cover_every_task_once():
    splits = {t["task_id"]: t["split"] for t in rows("tasks.ndjson")}
    lines = rows("predictions.ndjson")
    keys = {(p["task_id"], p["arm"], p["trial_no"]) for p in lines}
    assert keys == {(t, arm, 1) for t in splits for arm in ("majority", "rules", "model")}
    assert len(lines) == len(keys) == 180
    assert all(p["split"] == splits[p["task_id"]] for p in lines)


def test_predictions_name_their_inputs():
    lines = rows("predictions.ndjson")
    assert {p["taskset_sha256"] for p in lines} == {sha256("SHA256SUMS")}
    assert {p["artefact_sha256"] for p in lines if p["arm"] == "model"} == {sha256("model-stub.json")}
    assert {p["artefact_sha256"] for p in lines if p["arm"] != "model"} == {None}


def test_probabilities():
    for line in rows("predictions.ndjson"):
        if line["arm"] == "model":
            assert line["p_max"] == max(line["p"]) and abs(sum(line["p"]) - 1) < 1e-5
            assert line["pred"] == make_stub.CLASSES[line["p"].index(line["p_max"])]
        else:
            assert line["p"] is None and line["p_max"] is None


def test_golden_ids():
    ids = (STUB / "golden-ids.txt").read_text(encoding="utf-8").splitlines()
    calibration = {t["task_id"] for t in rows("tasks.ndjson") if t["split"] == "calibration"}
    assert ids == sorted(set(ids)) and len(ids) == 12 and set(ids) < calibration
    assert len(calibration - set(ids)) == 36


# The cases that the other tests need, among the calibration tasks that are not golden

def test_the_hard_cases_are_there():
    golden = set((STUB / "golden-ids.txt").read_text(encoding="utf-8").split())
    labels = {r["task_id"]: r for r in rows("labels.ndjson")}
    pred = {(p["task_id"], p["arm"]): p["pred"] for p in rows("predictions.ndjson")}
    seen = set()
    for task in rows("tasks.ndjson"):
        i = task["task_id"]
        if task["split"] == "calibration" and i not in golden:
            seen.add((pred[i, "model"] == pred[i, "rules"], pred[i, "model"] == labels[i]["label_observed"]))
    assert seen == {(True, True), (True, False), (False, True), (False, False)}
    for name, ambiguous, noisy in (("labels.ndjson", 3, 3), ("llm_labels.ndjson", 1, 1)):
        assert sum(r["ambiguous"] for r in rows(name)) == ambiguous
        assert sum(r["label_observed"] != r["fault_class"] for r in rows(name)) == noisy


# No holdout, and nothing that tells a label

def holdout_findings(folder):
    found = [p.name for p in folder.rglob("*") if re.search(r"labels\.holdout|holdout[-_.]?labels", p.name)]
    for path in folder.rglob("*.ndjson"):
        if '"split":"holdout"' in path.read_text(encoding="utf-8"):
            found.append(path.name)
    return found


def test_the_fixtures_hold_no_holdout(tmp_path):
    assert holdout_findings(ROOT / "fixtures") == []
    (tmp_path / "labels.holdout.ndjson").write_text("", encoding="utf-8")
    (tmp_path / "x.ndjson").write_text('{"split":"holdout"}\n', encoding="utf-8")
    assert sorted(holdout_findings(tmp_path)) == ["labels.holdout.ndjson", "x.ndjson"]


def test_no_class_name_in_the_tasks():
    names = [n for c in make_stub.CLASSES for n in (c, c.replace("_", " "))]
    for name in ("tasks.ndjson", "llm_tasks.ndjson"):
        text = (STUB / name).read_text(encoding="utf-8").lower()
        assert not [n for n in names if n in text]


# The checks of the offline job

def test_offline_checks():
    def find(*present):
        return lambda module: object() if module in present else None

    assert conftest.offline_findings({"PATH": "x"}, (3, 12), find()) == []
    region = "AWS_" + "REGION"
    found = conftest.offline_findings({region: "a-value"}, (3, 12), find())
    assert found == [f"the variable {region} is set"]
    assert conftest.offline_findings({}, (3, 12), find("boto3")) == ["boto3 is installed"]
    assert conftest.offline_findings({}, (3, 13), find()) == ["Python is not 3.12"]


def test_files_that_are_hashed_or_run_in_linux_use_lf():
    paths = [ROOT / "ci" / "offline.sh", ROOT / "probe.yaml", *(ROOT / "bootstrap").rglob("*.*"),
             *(ROOT / "tests" / "golden").iterdir(), *STUB.iterdir()]
    assert [p.name for p in paths if b"\r" in p.read_bytes()] == []
