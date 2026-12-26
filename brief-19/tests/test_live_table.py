"""The live-drill table on synthetic rows made by the row builder of tools/drill.py."""

import importlib.util
from pathlib import Path

import pytest

from b19_score import live_table, planfile

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("drill_for_live_table", ROOT / "tools" / "drill.py")
drill = importlib.util.module_from_spec(spec)
spec.loader.exec_module(drill)

PLAN = {"name": "synthetic"}
PLAN_SHA = planfile.plan_sha256(PLAN)
META = {"taskset_sha256": "a" * 64, "plan_sha256": PLAN_SHA, "thresholds_sha256": "b" * 64}


def row(n, arm="live-equals-offline", outcome="correct", **changes):
    made = drill.result_row(META, "b19-20270101T000000Z-00000000", f"dr-20270101T000000Z-{n:08x}", arm,
                            outcome, outcome == "correct", "2027-01-01T00:00:00Z")
    return {**made, **changes}


def full():
    return [row(n) for n in range(8)] + [row(8, "switch-off", run_id="b19-20270101T050000Z-11111111")]


def test_all_drills():
    table = live_table.build(full(), PLAN_SHA)
    assert (table["correct"], table["of"], table["missing"], table["switch_off"]) == (8, 8, 0, "correct")
    assert table["lower"] == pytest.approx(0.025 ** (1 / 8)) and table["upper"] == 1.0
    text = live_table.render(table)
    assert "8 of 8" in text and "`measured`" in text and "%" not in text.replace("95%", "")


def test_seven_rows_keep_the_denominator():
    table = live_table.build([row(n) for n in range(7)], PLAN_SHA)
    assert (table["correct"], table["of"], table["missing"], table["switch_off"]) == (7, 8, 1, None)
    assert table["upper"] < 1
    assert "7 of 8" in live_table.render(table)


def test_wrong_no_answer_and_switch_off_failure():
    rows = [row(0, outcome="wrong"), row(1, outcome="no_answer"), row(2), row(3, "switch-off", "wrong")]
    table = live_table.build(rows, PLAN_SHA)
    assert [table[k] for k in ("correct", "wrong", "no_answer", "missing")] == [1, 1, 1, 5]
    assert table["switch_off"] == "wrong"
    assert "a result object appeared" in live_table.render(table)


@pytest.mark.parametrize("planted, message", [
    (row(0, outcome="wrong"), "duplicate drill id"),
    (row(9, plan_sha256="c" * 64), "plan_sha256"),
    (row(9, config_hash="c" * 64), "config_hash"),
    (row(9), "more than 8"),
    (row(9, "switch-off", run_id="b19-20270101T050000Z-11111111"), "more than 1"),
    (row(9, source="sim"), "measured"),
    (row(9, suite_id="b19-drift"), "measured"),
    (row(9, is_correct=False), "disagree"),
    (row(9, arm="data-drift"), "unknown"),
])
def test_planted_faults(planted, message):
    with pytest.raises(ValueError, match=message):
        live_table.build(full() + [planted], PLAN_SHA)


def later(n, hour, outcome="correct", arm="live-equals-offline"):
    return row(n, arm, outcome, run_id=f"b19-20270101T{hour:02d}0000Z-22222222")


def detail(made, mode="eight", package="d" * 64):
    return {"drill_run_id": made["task_id"], "run_id": made["run_id"], "mode": mode, "package_sha256": package}


def test_a_repeat_does_not_raise_the_headline():
    rows = [row(n) for n in range(7)] + [row(7, outcome="no_answer")]
    again = later(20, 9)
    details = [detail(r) for r in rows] + [detail(again, "repeat-one")]
    table = live_table.build(rows + [again], PLAN_SHA, details)
    assert (table["correct"], table["no_answer"], table["missing"]) == (7, 1, 0)
    assert table["other"] == {"correct": 1, "wrong": 0, "no_answer": 0}
    assert "7 of 8" in live_table.render(table) and "1 runs (correct 1" in live_table.render(table)


def test_the_last_full_round_counts():
    first = [row(n, outcome="wrong") for n in range(8)]
    second = [later(20 + n, 9) for n in range(8)]
    table = live_table.build(first + second, PLAN_SHA)
    assert (table["correct"], table["other"]["wrong"]) == (8, 8)


def test_a_single_row_without_a_detail_is_not_guessed():
    rows = [row(n) for n in range(8)]
    with pytest.raises(ValueError, match="cannot tell"):
        live_table.build(rows + [later(20, 9, "no_answer")], PLAN_SHA)


def test_one_package_per_round():
    rows = full()
    details = [detail(r) for r in rows[:-1]]
    details[0]["package_sha256"] = "e" * 64
    with pytest.raises(ValueError, match="package_sha256"):
        live_table.build(rows, PLAN_SHA, details)


def test_a_repeated_switch_off_run():
    rows = full()
    rows[-1] = row(8, "switch-off", "wrong", run_id="b19-20270101T050000Z-11111111")
    table = live_table.build(rows + [later(30, 9, arm="switch-off")], PLAN_SHA)
    assert (table["switch_off"], table["switch_off_earlier"]) == ("correct", ["wrong"])
    assert "Earlier switch-off runs" in live_table.render(table)


def test_another_plan():
    with pytest.raises(ValueError, match="another plan"):
        live_table.build(full(), "d" * 64)


def test_report_without_and_with_the_file(tmp_path):
    assert live_table.report(tmp_path) == "not measured yet"
    (tmp_path / "plan").mkdir()
    (tmp_path / planfile.PLAN_REL).write_bytes(planfile.canonical(PLAN))
    (tmp_path / "results").mkdir()
    (tmp_path / live_table.RESULTS).write_bytes(b"".join(drill.line(r) for r in full()))
    assert "8 of 8" in live_table.report(tmp_path)
