"""Tables of step 13 on hand-made alarms; no stream of control_b or drift is replayed."""

import json

import pytest

from b19_score import aggregate, planfile, score
from b19_score.stats import cp_bound

PLAN = planfile.load_plan()
COMMON = {"run_id": "b19-test", "plan_sha256": planfile.plan_sha256(PLAN), "config_hash": "c" * 64}
ONSET = 20


def make(alarms=lambda split, drift_type, arm, i: []):
    """The three files as lists; ``alarms`` returns (batch, channel) pairs of one stream and arm."""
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
            found = [{"batch": b, "channel": c, "detail_feature": channel if drift_type else None}
                     for b, c in alarms(split, drift_type, arm, i)]
            detail = score.score_stream(found, arm, injection)
            row = score.result_row(detail, task_id, COMMON)
            (drift if drift_type else control).append(row)
            details.append({**detail, "suite_id": row["suite_id"], "task_id": task_id,
                            "run_id": COMMON["run_id"], "plan_sha256": COMMON["plan_sha256"]})
    return control, drift, details


def cell(out, drift_type, arm):
    [row] = [r for r in out["detection"] if (r["drift_type"], r["arm"]) == (drift_type, arm)]
    return row


def arm_row(out, arm):
    [row] = [r for r in out["control"] if r["arm"] == arm]
    return row


def build(alarms=lambda *a: []):
    return aggregate.build(*make(alarms), PLAN)


def test_shape_and_every_expected_cell_fails_without_alarms():
    out = build()
    assert (len(out["detection"]), len(out["control"]), len(out["failures"])) == (30, 5, 7)
    assert sum(r["expectation"] == "expected" for r in out["detection"]) == 7
    row = cell(out, "covariate_shift", "data-drift")
    assert (row["detected"], row["of"], row["lower_bound"]) == (0, 20, 0.0)
    assert (row["delay"]["median"], row["delay"]["median_is_lower_bound"]) == (5.0, True)
    assert row["channel"] == {"correct": 0, "exact": 0, "of": 0, "lower_bound": None,
                              "zero_share": None, "chance_correct": 1, "chance_of": 12}
    assert out["budget"]["met"] is True


@pytest.mark.parametrize("k, failed", [(18, False), (17, True)])
def test_failure_limit_and_misses_stay(k, failed):
    def alarms(split, drift_type, arm, i):
        hit = (drift_type, arm) == ("class_mix", "prediction-drift") and i < k
        return [(ONSET + 1, "pred_mean")] if hit else []

    out = build(alarms)
    row = cell(out, "class_mix", "prediction-drift")
    assert (row["detected"], row["of"], row["delay"]["missed"]) == (k, 20, 20 - k)
    assert row["lower_bound"] == pytest.approx(cp_bound(k, 20))
    assert row["channel"] is None and row["named_channels"] == {"pred_mean": k}
    assert any(f["arm"] == "prediction-drift" for f in out["failures"]) is failed


def test_broken_feature_counts_zero_share_and_prints_strict():
    def alarms(split, drift_type, arm, i):
        if drift_type != "broken_feature" or arm not in ("data-drift", "psi") or i >= 10:
            return []
        return [(ONSET, "x_03" if i < 4 else "zero_or_missing" if i < 9 else "x_04")]

    out = build(alarms)
    channel = cell(out, "broken_feature", "data-drift")["channel"]
    assert (channel["correct"], channel["exact"], channel["zero_share"], channel["of"]) == (9, 4, 5, 10)
    assert channel["lower_bound"] == pytest.approx(cp_bound(9, 10))
    assert (channel["chance_correct"], channel["chance_of"]) == (2, 12)
    psi = cell(out, "broken_feature", "psi")["channel"]
    assert (psi["chance_correct"], psi["chance_of"]) == (1, 13)
    assert cell(out, "broken_feature", "accuracy")["channel"] is None
    assert cell(out, "class_mix", "data-drift")["channel"] is None


def test_baseline_row_carries_its_false_alarms():
    def alarms(split, drift_type, arm, i):
        if arm != "static-limit":
            return []
        if split == "control_b":
            return [(1, "x_01"), (2, "x_01")] if i < 12 else []
        return [(3, "x_01"), (ONSET, "x_03")]

    out = build(alarms)
    row = cell(out, "covariate_shift", "static-limit")
    assert (row["expectation"], row["detected"]) == ("baseline", 20)
    assert row["drift_false_alarm_streams"] == 20
    assert (row["control_alarm_batches"], row["control_of_batches"]) == (24, 1800)
    assert (row["control_alarm_streams"], row["control_of_streams"]) == (12, 30)
    assert row["control_stream_upper_bound"] == pytest.approx(cp_bound(12, 30, side="upper"))
    assert arm_row(out, "static-limit")["within_budget"] is None
    assert out["budget"]["met"] is True  # baselines do not decide
    assert not any(f["arm"] == "static-limit" for f in out["failures"])


@pytest.mark.parametrize("per_stream, streams, met", [
    (2, 5, True), (1, 8, True), (1, 9, False), (11, 1, False)])
def test_budget_needs_both_limits(per_stream, streams, met):
    def alarms(split, drift_type, arm, i):
        if split != "control_b" or arm != "accuracy" or i >= streams:
            return []
        return [(10 + b, "accuracy") for b in range(per_stream)]

    out = build(alarms)
    assert out["budget"]["per_monitor"]["accuracy"] is met and out["budget"]["met"] is met
    row = arm_row(out, "accuracy")
    assert (row["of_batches"], row["of_scorable_batches"]) == (1800, 1710)
    assert row["scorable_batch_upper_bound"] == pytest.approx(
        cp_bound(per_stream * streams, 1710, side="upper"))
    assert arm_row(out, "data-drift")["scorable_batch_upper_bound"] is None


def test_stream_bound_is_not_taken_over_batches():
    row = arm_row(build(), "data-drift")
    assert row["stream_upper_bound"] == pytest.approx(cp_bound(0, 30, side="upper"))


@pytest.mark.parametrize("damage", [
    lambda c, d, x: d.pop(),
    lambda c, d, x: d.__setitem__(0, d[1]),
    lambda c, d, x: c[0].update(violation=True),
    lambda c, d, x: c[0].update(run_id="other"),
    lambda c, d, x: [r.update(plan_sha256="0" * 64) for r in [*c, *d, *x]],
])
def test_broken_files_fail(damage):
    files = make()
    damage(*files)
    with pytest.raises(ValueError):
        aggregate.build(*files, PLAN)


def test_tables_reads_the_files(tmp_path):
    files = make()
    for name, rows in zip(aggregate.RESULTS, files):
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes("".join(json.dumps(r) + "\n" for r in rows).encode())
    (tmp_path / "plan").mkdir()
    (tmp_path / planfile.PLAN_REL).write_bytes(planfile.canonical(PLAN))
    assert aggregate.tables(tmp_path) == aggregate.build(*files, PLAN)
    (tmp_path / aggregate.RESULTS[2]).unlink()
    with pytest.raises(FileNotFoundError):
        aggregate.tables(tmp_path)


@pytest.mark.parametrize("k, bound", [(20, 0.861), (19, 0.784), (18, 0.717)])
def test_detection_bound_is_the_lower_one_over_20_streams(k, bound):
    def alarms(split, drift_type, arm, i):
        hit = (drift_type, arm) == ("unseen_class", "data-drift") and i < k
        return [(ONSET, "x_01")] if hit else []

    out = build(alarms)
    assert cell(out, "unseen_class", "data-drift")["lower_bound"] == pytest.approx(bound, abs=5e-4)
    row = arm_row(out, "data-drift")
    assert (row["drift_detected"], row["drift_of"]) == (k, 120)
    assert PLAN["interval"]["detection_side"] == "lower" and PLAN["unit"] == "stream"
