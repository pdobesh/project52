import hashlib
import json
import sys
import types
from pathlib import Path

import jsonschema
import pytest

from b19_score import score

SCHEMA = Path(__file__).resolve().parents[2] / "brief-16" / "contracts" / "eval-result-v1.schema.json"
SHIFT = {"type": "covariate_shift", "onset_batch": 20, "channel": "x_03"}


def alarm(batch, channel="x_03"):
    return {"batch": batch, "channel": channel}


def scored(batches, arm="data-drift", injection=SHIFT):
    return score.score_stream([alarm(b) for b in batches], arm, injection)


@pytest.mark.parametrize("batch, delay", [(20, 1), (24, 5)])
def test_detection_inside_horizon(batch, delay):
    out = scored([batch])
    assert (out["detected"], out["delay_batches"], out["n_false_alarms"]) == (True, delay, 0)


def test_miss_after_horizon():
    out = scored([25])
    assert (out["detected"], out["delay_batches"], out["delay_censored"]) == (False, 5, True)
    assert out["first_valid_batch"] == 25 and out["named_channel"] is None


def test_false_alarm_does_not_cancel_detection():
    out = scored([19, 21])
    assert (out["detected"], out["delay_batches"], out["n_false_alarms"]) == (True, 2, 1)
    assert out["first_false_batch"] == 19


def test_accuracy_lag():
    early = scored([22], "accuracy")
    assert (early["detected"], early["n_false_alarms"], early["n_scorable"]) == (False, 1, 57)
    out = scored([23], "accuracy")
    assert (out["delay_batches"], out["delay_labelled_batches"], out["channel_match"]) == (4, 1, None)


def test_empty_and_gradual_horizon():
    assert scored([])["delay_censored"] is True
    out = scored([34], injection={**SHIFT, "type": "gradual_ramp"})
    assert (out["detected"], out["delay_batches"], out["horizon"]) == (True, 15, 15)


@pytest.mark.parametrize("kind, named, match", [
    ("covariate_shift", "x_03", "exact"), ("covariate_shift", "x_04", "other"),
    ("broken_feature", "zero_or_missing", "zero-share")])
def test_channel_match(kind, named, match):
    found = {**alarm(20, named), "detail_feature": SHIFT["channel"]}
    out = score.score_stream([found], "data-drift", {**SHIFT, "type": kind})
    assert out["channel_match"] == match


def test_two_alarms_in_one_batch_fail():
    with pytest.raises(ValueError):
        scored([20, 20])


@pytest.mark.parametrize("detected, missed, median, bound", [
    (11, 9, 2.0, False), (10, 10, 3.5, True), (0, 20, 5.0, True)])
def test_censored_median(detected, missed, median, bound):
    out = score.censored_median([(2, False)] * detected + [(5, True)] * missed)
    assert (out["median"], out["median_is_lower_bound"], out["missed"]) == (median, bound, missed)


@pytest.mark.parametrize("k, expected", [(20, 0.861), (19, 0.784), (18, 0.717)])
def test_detection_bounds_keep_misses(k, expected):
    details = [scored([21])] * k + [scored([])] * (20 - k)
    out = score.detection_summary(details)
    assert (out["detected"], out["of"]) == (k, 20)
    assert out["lower_bound"] == pytest.approx(expected, abs=5e-4)


def test_control_summary_and_budget():
    quiet = score.score_stream([], "data-drift")
    noisy = score.score_stream([alarm(3), alarm(9)], "data-drift")
    out = score.control_summary([noisy] * 5 + [quiet] * 25)
    assert (out["alarm_batches"], out["of_batches"], out["alarm_streams"]) == (10, 1800, 5)
    assert out["within_budget"] is True
    assert score.control_summary([noisy] * 6 + [quiet] * 24)["within_budget"] is False
    with pytest.raises(ValueError):
        score.control_summary([noisy, scored([])])


@pytest.mark.parametrize("injection, batches, outcome, violation", [
    (None, [], "correct", False), (None, [4], "wrong", True),
    (SHIFT, [19, 21], "correct", True), (SHIFT, [], "wrong", False)])
def test_result_rows_match_schema(injection, batches, outcome, violation):
    common = {"run_id": "b19-20270101T000000Z-00000000", "plan_sha256": "a" * 64,
              "taskset_sha256": "b" * 64, "config_hash": "c" * 64,
              "occurred_at": "2027-01-01T00:00:00Z"}
    row = score.result_row(scored(batches, injection=injection), "0" * 16, common)
    jsonschema.validate(row, json.loads(SCHEMA.read_text(encoding="utf-8")))
    assert (row["outcome"], row["violation"]) == (outcome, violation)


class NoTag(Exception):
    pass


def refuse(split, **kwargs):
    raise NoTag


def fake_planfile(monkeypatch, require_tag):
    fake = types.ModuleType("b19_score.planfile")
    fake.require_tag = require_tag
    monkeypatch.setitem(sys.modules, "b19_score.planfile", fake)


@pytest.fixture
def no_tag(monkeypatch):
    fake_planfile(monkeypatch, refuse)


@pytest.mark.parametrize("split", ["control_b", "drift"])
def test_gated_split_without_tag_is_refused(no_tag, split):
    with pytest.raises(NoTag):
        score.require_tag_for([split])


def test_each_gated_split_is_checked(monkeypatch, tmp_path):
    seen = []
    fake_planfile(monkeypatch, lambda split, **kw: seen.append((split, kw["root"])) or "a" * 64)
    assert score.require_tag_for(["drift", "control_b"], tmp_path) == "a" * 64
    assert seen == [("control_b", tmp_path), ("drift", tmp_path)]


def test_run_refuses_before_touching_anything(no_tag, tmp_path):
    with pytest.raises(NoTag):
        score.run(root=tmp_path)
    assert list(tmp_path.iterdir()) == []


def test_real_guard_refuses_outside_a_tagged_repository(tmp_path):
    from b19_score import planfile

    with pytest.raises(planfile.PlanError):
        score.run(root=tmp_path)
    assert list(tmp_path.iterdir()) == []


def test_missing_planfile_refuses(monkeypatch):
    monkeypatch.setitem(sys.modules, "b19_score.planfile", None)
    with pytest.raises(ImportError):
        score.require_tag_for(["drift"])


def test_control_a_needs_no_tag(no_tag):
    assert score.require_tag_for(["control_a"]) is None


def test_replayed_rows_must_be_the_frozen_bytes():
    from b19_stream import generate, layout

    stub = Path(score.ROOT) / "fixtures" / "stub"
    listed = dict(reversed(line.split(None, 1)) for line in (stub / "SHA256SUMS").read_text().splitlines())
    listed = {name.strip().lstrip("*"): digest for name, digest in listed.items()}
    batches = list(generate.generate_stream("stream-stub-v1", 0))
    task_id = layout.stream_id("stream-stub-v1", 0)
    score.check_stream_bytes(batches, task_id, listed)
    with pytest.raises(ValueError):
        score.check_stream_bytes(batches[:-1], task_id, listed)


def test_other_control_a_counts_stop_the_run():
    replays = [{"data-drift": [{"batch": 1}]}, {"data-drift": []}]
    score.check_control_a(replays, {"monitors": {"data-drift": {"alarms": 1}}})
    with pytest.raises(ValueError):
        score.check_control_a(replays, {"monitors": {"data-drift": {"alarms": 2}}})


def test_the_detail_records_match_their_schema():
    schema = json.loads((Path(score.ROOT) / "contracts" / "stream-detail-v1.schema.json").read_bytes())
    for injection, batches in ((None, [3]), (SHIFT, [19, 21]), (SHIFT, [])):
        record = {**scored(batches, injection=injection), "schema": "stream-detail/v1", "run_id": "r",
                  "suite_id": "b19-drift", "task_id": "0" * 16, "split": "drift", "plan_sha256": "0" * 64}
        jsonschema.validate(record, schema)


@pytest.mark.parametrize("feature,match", [("x_03", "zero-share"), ("x_07", "other"), (None, "other")])
def test_zero_share_counts_only_with_the_injected_feature(feature, match):
    out = score.score_stream([{**alarm(20, "zero_or_missing"), "detail_feature": feature}], "data-drift",
                             {**SHIFT, "type": "broken_feature"})
    assert out["channel_match"] == match


def test_the_scorer_covers_every_stream_of_the_frozen_set():
    from b19_stream import layout

    assert score.N_STREAMS == layout.FULL_SHAPE.n_streams
