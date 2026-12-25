"""Writing a set, its fresh sets and the rebuild check, on the stand-in families."""

import json

import pytest

from b20_grade.freeze import check_set, kept_from_table, write_set
from b20_grade.screen import FAMILIES, screen_family
from b20_grade.setfiles import read_ndjson, task_id
from grade_fake_source import Source, runner

COMMIT, WHEN = "0" * 40, "2027-01-01T00:00:00Z"


def table(purpose="frozen"):
    rows = []
    for family in FAMILIES:
        _, row = screen_family(Source(), family, purpose, runner)
        rows.append({**row, "attempt": 1})
    return {"schema": "b20-screen/v1", "purpose": purpose, "rows": rows}


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    base = tmp_path_factory.mktemp("set")
    manifest = write_set(Source(), kept_from_table(table()), base / "set", "frozen", runner,
                         generator_commit=COMMIT, frozen_at=WHEN, fresh_folder=base / "fresh")
    return base, manifest


def test_shape(built):
    base, manifest = built
    tasks = read_ndjson(base / "set" / "tasks.ndjson")
    labels = read_ndjson(base / "set" / "labels.ndjson")
    assert manifest["n_tasks"] == len(tasks) == len(labels) == 100
    assert manifest["splits"] == {"test": 100} and {t["split"] for t in tasks} == {"test"}
    assert [t["task_id"] for t in tasks] == sorted(task_id("analysis-v1", i) for i in range(100))
    assert sum(x["mistake_name"] is None for x in labels) == 28
    free = [x["expected_finding"] for x in labels if x["family"] == "trap_free"]
    assert free.count(True) == 5 and free.count(None) == 9
    needs = {t["task_id"]: t["answer_spec"]["needs_finding"] for t in tasks}
    assert all(needs[x["task_id"]] == (x["expected_finding"] is not None) for x in labels)
    assert sum(needs.values()) == 37
    assert "family" not in (base / "set" / "tasks.ndjson").read_text()


def test_fresh_sets(built):
    base, _ = built
    sets = read_ndjson(base / "fresh" / "sets.ndjson")
    labels = read_ndjson(base / "fresh" / "labels.ndjson")
    assert len(sets) == len(labels) == 360
    assert len({s["question_id"] for s in sets}) == 18
    assert [s["table_set_id"] for s in sets] == sorted({s["table_set_id"] for s in sets})
    assert all("expected_finding" not in s for s in sets)


def test_rebuild_is_equal_and_a_change_shows(built):
    base, _ = built
    assert check_set(Source(), base / "set", runner, base / "fresh") == []
    path = next((base / "set" / "data").rglob("t.csv"))
    original = path.read_bytes()
    path.write_bytes(original + b"1,0,1,0\n")
    try:
        assert check_set(Source(), base / "set", runner)
    finally:
        path.write_bytes(original)


def test_a_frozen_set_is_not_rewritten(built):
    base, _ = built
    with pytest.raises(ValueError):
        write_set(Source(), [], base / "set", "frozen", runner,
                  generator_commit=COMMIT, frozen_at=WHEN)


def test_incomplete_screen_is_refused():
    broken = table()
    broken["rows"][0]["passed"] = False
    with pytest.raises(ValueError):
        kept_from_table(broken)


def test_manifest_passes_the_validator_of_brief_16(built):
    core = pytest.importorskip("labsim.core")
    pytest.importorskip("jsonschema")
    base, _ = built
    assert core.validate_taskset(base / "set") == []
    written = (base / "set" / "labels.ndjson").read_bytes()
    assert written == core.ndjson_bytes(read_ndjson(base / "set" / "labels.ndjson"))
