"""Markdown of the result blocks on hand-made alarms; no stream of control_b or drift is replayed."""

import json
import re

import pytest

from b19_score import aggregate, live_table, planfile, readme_blocks, result_tables, score
from b19_score.stats import cp_bound
from b19_stream import layout

PLAN = planfile.load_plan()
COMMON = {"run_id": "b19-test", "plan_sha256": planfile.plan_sha256(PLAN), "config_hash": "c" * 64}
ONSET = 20


def make(alarms=lambda split, drift_type, arm, i: []):
    control, drift, details = [], [], []
    streams = [("control_b", None, i) for i in range(30)]
    streams += [("drift", t, i) for t in planfile.DRIFT_TYPES for i in range(20)]
    for number, (split, drift_type, i) in enumerate(streams):
        task_id = f"{number:016x}"
        injection = None
        if drift_type:
            channel = "x_03" if drift_type in aggregate.CHANNEL_TYPES else None
            injection = {"type": drift_type, "onset_batch": ONSET, "channel": channel}
        for arm in score.ARMS:
            found = [{"batch": b, "channel": c} for b, c in alarms(split, drift_type, arm, i)]
            detail = score.score_stream(found, arm, injection)
            row = score.result_row(detail, task_id, COMMON)
            (drift if drift_type else control).append(row)
            details.append({**detail, "suite_id": row["suite_id"], "task_id": task_id,
                            "run_id": COMMON["run_id"], "plan_sha256": COMMON["plan_sha256"]})
    return control, drift, details


def mixed(split, drift_type, arm, i):
    if split == "control_b":
        return [(1, "x_01"), (2, "x_01")] if arm in ("static-limit", "accuracy") and i < 12 else []
    if (drift_type, arm) == ("covariate_shift", "data-drift") and i < 17:
        return [(ONSET + 1, "x_03")]
    if (drift_type, arm) == ("class_mix", "prediction-drift"):
        return [(3, "pred_mix"), (ONSET, "pred_mix")]
    return []


def build(alarms=mixed):
    return aggregate.build(*make(alarms), PLAN)


def line(text, *starts):
    prefix = "| " + " | ".join(starts) + " |"
    [found] = [row for row in text.splitlines() if row.startswith(prefix)]
    return [cell.strip() for cell in found.strip("|").split("|")]


def test_detection_rows_counts_bounds_delays_channels():
    text = result_tables.render_detection(build())
    assert sum(row.startswith("| `") for row in text.splitlines()) == 30
    cells = line(text, "`covariate_shift`", "`data-drift`")
    assert cells[2] == "expected"
    assert cells[3] == f"17 of 20 (lower {cp_bound(17, 20):.3f}), H = 5"
    assert cells[4] == "median 2; range 2 to ≥ 5; missed 3 of 20"
    assert cells[5] == f"17 of 17 (lower {cp_bound(17, 17):.3f}); chance 1 of 12"
    assert cells[6] == f"0 of 20 (upper {cp_bound(0, 20, side='upper'):.3f})"
    mix = line(text, "`class_mix`", "`prediction-drift`")
    assert mix[5] == "— (named: `pred_mix` 20)"
    assert mix[6] == "20 of 20 (upper 1.000)"
    assert line(text, "`gradual_ramp`", "`data-drift`")[4] == "≥ 15; missed 20 of 20"
    assert line(text, "`concept_swap`", "`data-drift`")[2] == "not expected"
    assert COMMON["plan_sha256"] in text and "estimate" in text and "prove" not in text


def test_baseline_row_holds_its_false_alarms():
    cells = line(result_tables.render_detection(build()), "`covariate_shift`", "`static-limit`")
    assert cells[2] == "baseline"
    assert cells[7] == (f"24 of 1,800 (upper {cp_bound(24, 1800, side='upper'):.4f}) batches; "
                        f"12 of 30 (upper {cp_bound(12, 30, side='upper'):.3f}) streams")


def test_control_table_and_budget():
    text = result_tables.render_control(build())
    assert "All three monitors: not met." in text
    assert line(text, "`static-limit`")[5] == "reported only"
    assert line(text, "`data-drift`")[5] == "met"
    accuracy = line(text, "`accuracy`")
    assert accuracy[3].startswith("24 of 1,710 (upper ") and accuracy[5] == "not met"
    assert PLAN["budget"]["max_alarm_batches"] == 10 and PLAN["budget"]["max_alarm_streams"] == 8


def test_failures():
    text = result_tables.render_failures(build())
    assert "`covariate_shift`, `data-drift`: detected 17 of 20" in text
    assert "`accuracy`: budget not met, 24 of 1,800" in text
    assert "`static-limit`" not in text
    assert f"{PLAN['cell_failure']['min_detected']} of {PLAN['cell_failure']['of']}" in text
    clean = result_tables.render_failures(build(lambda split, t, arm, i: [] if t is None else [(ONSET + 3, "x_03")]))
    assert clean.startswith("No expected cell")


def test_cost():
    text = result_tables.render_cost()
    assert "offline work USD 0" in text and "live drills not measured yet" in text


def test_no_bare_percentage():
    out = build()
    text = "".join((result_tables.render_detection(out), result_tables.render_control(out),
                    result_tables.render_failures(out)))
    assert not re.search(r"\d\s?%(?!\.)", text.replace("one-sided 95%", "").replace("upper 95%", ""))


def write(root, files):
    (root / "plan").mkdir()
    (root / planfile.PLAN_REL).write_bytes(planfile.canonical(PLAN))
    for name, rows in zip(aggregate.RESULTS, files):
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes("".join(json.dumps(r) + "\n" for r in rows).encode())


def test_blocks_without_result_files(tmp_path):
    write(tmp_path, ())
    table = result_tables.detection_block(tmp_path)
    assert table.count(result_tables.NOT_YET) == 30 * 5
    assert line(table, "`class_mix`", "`prediction-drift`")[2] == "expected"
    assert result_tables.control_block(tmp_path).count(result_tables.NOT_YET) == 5 * 4
    assert result_tables.failures_block(tmp_path).startswith("Not measured yet.")
    assert list(tmp_path.rglob("*.ndjson")) == []


def test_blocks_read_the_files(tmp_path):
    files = make(mixed)
    write(tmp_path, files)
    out = aggregate.build(*files, PLAN)
    assert result_tables.detection_block(tmp_path) == result_tables.render_detection(out)
    assert result_tables.control_block(tmp_path) == result_tables.render_control(out)
    assert result_tables.failures_block(tmp_path) == result_tables.render_failures(out)


@pytest.mark.parametrize("block", ["detection_block", "control_block", "failures_block"])
def test_incomplete_result_files_raise(tmp_path, block):
    write(tmp_path, make())
    (tmp_path / aggregate.RESULTS[2]).unlink()
    with pytest.raises(result_tables.TableError):
        getattr(result_tables, block)(tmp_path)


def test_zero_without_positive_control_is_said():
    out = build(lambda *a: [])
    text = result_tables.render_control(out)
    assert line(text, "`data-drift`")[5] == "met, no positive control"
    assert "`data-drift` 0 of 120" in text
    assert "`accuracy`: detected 0 of 120 drift streams" in result_tables.render_failures(out)
    seen = result_tables.render_control(build())
    assert line(seen, "`data-drift`")[5] == "met" and "`data-drift` 17 of 120" in seen


def live_rows(outcomes, switch_off="correct"):
    arms = [(live_table.EQUALS, o) for o in outcomes]
    arms += [(live_table.SWITCH_OFF, switch_off)] if switch_off else []
    return [{"run_id": "live-1", "suite_id": live_table.SUITE, "source": "measured", "arm": arm, "task_id": f"d{i}",
             "outcome": outcome, "is_correct": outcome == "correct", "plan_sha256": COMMON["plan_sha256"],
             "config_hash": "c" * 64, "taskset_sha256": "d" * 64} for i, (arm, outcome) in enumerate(arms)]


def test_failures_list_the_live_drills(tmp_path):
    write(tmp_path, make(mixed))
    assert "Live runs: not measured yet." in result_tables.failures_block(tmp_path)
    path = tmp_path / live_table.RESULTS
    path.write_bytes("".join(json.dumps(r) + "\n" for r in live_rows(["correct"] * 5 + ["wrong", "no_answer"],
                                                                      "wrong")).encode())
    text = result_tables.failures_block(tmp_path)
    assert "1 of 8 differ" in text and "1 of 8 gave no answer" in text and "1 of 8 have no result row" in text
    assert "Switch-off run: left a result object." in text and "not measured yet" not in text
    path.write_bytes(b"{}\n")
    with pytest.raises(result_tables.TableError):
        result_tables.failures_block(tmp_path)


def test_end_to_end_on_files_written_like_score(tmp_path, monkeypatch):
    """``score._compute`` on made-up alarms; no stream is generated, replayed or scored."""
    def replay(taskset_id, s, model, reference, thresholds, listed=None):
        kind = layout.drift_type_of(s, taskset_id)
        by_arm = {arm: [] for arm in score.ARMS}
        if kind == "covariate_shift":
            alarm = {"batch": 45, "channel": "x_03", "detail_feature": None}
            by_arm["data-drift"] = [alarm]
        return by_arm

    def injection(taskset_id, s):
        kind = layout.drift_type_of(s, taskset_id)
        return {"type": kind, "onset_batch": 44, "channel": "x_03" if kind in aggregate.CHANNEL_TYPES else None}

    monkeypatch.setattr(score, "_replay", replay)
    monkeypatch.setattr(score, "check_set", lambda folder, digest: {})
    monkeypatch.setattr(score, "check_control_a", lambda replays, calibration: None)
    monkeypatch.setattr(layout, "injection", injection)
    digest = PLAN["taskset"]["taskset_sha256"]
    common = score._common("b19-test", COMMON["plan_sha256"], digest, {"sha256": "c" * 64},
                           "2027-01-01T00:00:00Z")
    found = score._compute(score.ROOT, common, COMMON["plan_sha256"], digest, None, None, None)
    write(tmp_path, ())
    for target, rows in zip(score._targets(tmp_path / "results"), found):
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(score._lines(rows))

    blocks = readme_blocks.build(tmp_path)
    cells = line(blocks["table1"], "`covariate_shift`", "`data-drift`")
    assert cells[3] == f"20 of 20 (lower {cp_bound(20, 20):.3f}), H = 5"
    assert cells[4] == "median 2; range 2 to 2; missed 0 of 20"
    assert line(blocks["budget"], "`data-drift`")[5] == "met"
    assert line(blocks["budget"], "`accuracy`")[5] == "met, no positive control"
    assert "`gradual_ramp`, `data-drift`: detected 0 of 20" in blocks["failures"]
    assert "are scored" in blocks["status"]
