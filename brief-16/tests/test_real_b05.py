"""Brief 5: the extracted lines, the report line of the brief and the table "Real sets"."""

import json
import shutil

import pytest
from jsonschema import Draft202012Validator

from analysis.reanalysis import REAL, analyse, table
from evalstats import MissingTaskKey
from evalstats.report import discordant, load_sets, report, task_passes
from labsim.core import dumps_line

SCHEMA = json.loads((REAL.parents[1] / "contracts" / "eval-result-v1.schema.json").read_text(encoding="utf-8"))
LINE = "rules 15 of 15, agent 7 of 15 (0.21 to 0.73); 8 tasks differ, all one way; exact McNemar p=0.0078"


@pytest.fixture(scope="module")
def b05():
    (found,) = [s for s in load_sets(REAL) if s[0]["suite_id"] == "b16-real-b05"]
    return found


def test_lines_follow_the_schema(b05):
    check = Draft202012Validator(SCHEMA)
    meta, rows = b05
    assert [error.message for row in rows for error in check.iter_errors(row)] == []
    assert {row["source"] for row in rows} == {"real"}
    assert {row["suite_id"] for row in rows} == {meta["suite_id"]}
    text = "".join(dumps_line(row) + "\n" for row in rows)
    assert text == (REAL / meta["file"]).read_bytes().decode("utf-8")


def test_trials_per_arm(b05):
    _, rows = b05
    count = {arm: sum(row["arm"] == arm for row in rows) for arm in ("rules", "single-shot", "tool")}
    assert count == {"rules": 15, "single-shot": 45, "tool": 45}
    assert len({row["task_id"] for row in rows}) == 15


def test_no_case_name_of_brief_5(b05):
    """Its case names name the fault."""
    text = (REAL / b05[0]["file"]).read_text(encoding="utf-8")
    assert not [word for word in ("oom", "disk", "backup", "healthy", "release", "inject") if word in text]


def test_report_prints_the_line_of_the_brief_and_both_modes():
    lines = report(REAL).splitlines()
    assert lines[0] == f"Brief 5: {LINE}"
    assert "single-shot" in lines[1]
    assert "tool 6 of 15" in lines[2] and "9 tasks differ" in lines[2] and "p=0.0039" in lines[2]


def test_reanalysis(b05):
    rules, single, tool = analyse(*b05)
    assert [(x["arm"], x["k"], x["n"]) for x in (rules, single, tool)] == [
        ("rules", 15, 15), ("single-shot", 7, 15), ("tool", 6, 15)
    ]
    for item in (single, tool):
        assert item["pooled_n"] == 45 and item["design_effect"] > 1
        width = item["interval"][1] - item["interval"][0]
        assert item["pooled_interval"][1] - item["pooled_interval"][0] < width
    assert "WRONG METHOD" in table() and "Source: real" in table()


def test_a_tie_is_not_a_pass():
    rows = [{"arm": "A", "task_id": "t", "trial_no": i, "is_correct": i == 1, "source": "real"} for i in (1, 2)]
    assert task_passes(rows) == {"A": {"t": False}}


def test_discordant_names_the_side_and_needs_the_same_tasks():
    passes = {"rules": {"a": True, "b": False, "c": True}, "x": {"a": False, "b": True, "c": False}}
    assert discordant(passes, "rules", "x") == (2, 1)
    with pytest.raises(ValueError, match="same tasks"):
        discordant({"rules": {"a": True}, "x": {"b": True}}, "rules", "x")


def test_line_without_task_is_refused(b05):
    row = dict(b05[1][0])
    del row["task_id"]
    with pytest.raises(MissingTaskKey):
        task_passes([row])


def copy_real(tmp_path):
    folder = tmp_path / "real"
    folder.mkdir()
    for path in REAL.glob("b16-real-b05.*"):
        shutil.copy(path, folder)
    return folder


def test_changed_data_is_refused(tmp_path):
    folder = copy_real(tmp_path)
    assert load_sets(folder)
    data = folder / "b16-real-b05.ndjson"
    data.write_bytes(data.read_bytes().replace(b'"is_correct":false', b'"is_correct":true', 1))
    with pytest.raises(ValueError, match="differs from the hash"):
        load_sets(folder)


def test_data_without_provenance_is_refused(tmp_path):
    folder = copy_real(tmp_path)
    (folder / "b16-real-b05.provenance.json").unlink()
    with pytest.raises(ValueError, match="no provenance"):
        load_sets(folder)
