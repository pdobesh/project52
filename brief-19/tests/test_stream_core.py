"""Seed rule, line writer, layout and the data-generating process."""

import json
from collections import Counter
from pathlib import Path

import numpy as np
import pytest

from b19_stream import core, dgp, generate, layout

SELFTEST = "stream-selftest"


def test_seed_control_value():
    assert core.seed_for(20270101, "triage", "triage-v1", "group", "0") == 6206899187888021546
    rng = core.rng_for(20270101, "triage", "triage-v1", "group", 0)
    assert abs(rng.standard_normal() - 0.623733) < 1e-6
    for purpose, index in (("signal", 0), ("group", 1)):
        other = core.rng_for(20270101, "triage", "triage-v1", purpose, index)
        assert abs(other.standard_normal() - 0.623733) > 1e-6


def test_line_writer():
    assert core.dumps_line({"b": 1, "a": -0.0000001}) == b'{"a":0.000000,"b":1}\n'
    with pytest.raises(ValueError):
        core.dumps_line({"a": float("nan")})


def test_fast_writer_gives_the_bytes_of_the_line_writer():
    tasks, labels = generate.generate_batch(SELFTEST, 0, 0)
    tasks[0]["x_01"] = -0.0
    tasks[1]["x_10"] = -0.0000001
    tasks[2]["f_01"] = -0.0
    assert generate.task_bytes(tasks) == core.ndjson_bytes(tasks)
    assert generate.label_bytes(labels) == core.ndjson_bytes(labels)
    assert b"-0.000000" not in generate.task_bytes(tasks)


def test_row_fields_ids_and_time():
    tasks, labels = generate.generate_batch(SELFTEST, 3, 2)
    assert len(tasks) == len(labels) == 200
    assert set(tasks[0]) == {"task_id", "group_id", "variant_no", "split", "service", "ts", "summary",
                             *dgp.SIGNALS, *dgp.FINGERPRINTS}
    assert set(labels[0]) == {"task_id", "fault_class", "difficulty", "confuser_class", "ambiguous",
                              "label_observed", "bayes_p"}
    assert [t["task_id"] for t in tasks] == [r["task_id"] for r in labels]
    assert len({t["task_id"] for t in tasks} | {t["group_id"] for t in tasks}) == 400
    assert tasks[0]["ts"] == "2027-01-06T00:00:00Z" and tasks[-1]["ts"] == "2027-01-06T23:52:48Z"
    assert generate.generate_batch(SELFTEST, None, 0)[0][0]["ts"] == "2026-09-26T00:00:00Z"
    assert all(r["confuser_class"] != r["fault_class"] for r in labels)
    assert all(0 < r["bayes_p"] <= 1 for r in labels)


def test_layout():
    assert [layout.split_of(s) for s in (0, 29, 30, 59, 60, 179)] == [
        "control_a", "control_a", "control_b", "control_b", "drift", "drift"]
    assert layout.drift_type_of(59) is None and layout.injection(layout.TASKSET_ID, 0) is None
    rows = layout.injections(SELFTEST)
    assert [r["stream_index"] for r in rows] == list(range(60, 180))
    assert Counter(r["type"] for r in rows) == {t: 20 for t in dgp.DRIFT_TYPES}
    assert all(11 <= r["onset_batch"] <= 40 for r in rows)
    for kind in dgp.CHANNEL_TYPES:
        assert Counter(r["channel"] for r in rows if r["type"] == kind) == {x: 2 for x in dgp.SIGNALS}
    broken = next(r for r in rows if r["type"] == "broken_feature")
    assert broken["expected_channels"] == [broken["channel"], "zero_or_missing"]
    assert layout.splits(layout.TASKSET_ID) == {
        "reference": 20000, "control_a": 360000, "control_b": 360000, "drift": 1440000}
    assert layout.splits(layout.STUB_TASKSET_ID) == {"reference": 2000, "demo": 4800}
    assert layout.batch_index(layout.TASKSET_ID, 179, 59) == 10899


def test_feature_sd_matches_the_plan():
    plan = (1.238, 1.117, 1.242, 1.136, 1.035, 1.009, 1.180, 1.187, 1.115, 0.852)
    assert np.allclose(dgp.feature_sd(), plan, atol=0.002)


def test_no_blas_in_the_generator():
    source = "".join(Path(m.__file__).read_text(encoding="utf-8") for m in (core, dgp, layout, generate))
    for word in (" @ ", ".dot(", "einsum", "matmul"):
        assert word not in source


def test_dgp_document_is_json_under_a_comment():
    text = dgp.document_bytes(SELFTEST, layout.ROOT_SEED, layout.description(SELFTEST)).decode()
    head, body = text.split("\n", 1)
    assert head.startswith("#") and json.loads(body)["signal_noise"] == {"sd": 0.8}


def test_constants_agree_with_the_monitor():
    constants = pytest.importorskip("b19_monitor.constants")
    assert tuple(constants.CLASSES) == dgp.CLASSES
    assert tuple(constants.FEATURES) == dgp.SIGNALS
    assert tuple(constants.FINGERPRINTS) == dgp.FINGERPRINTS
    assert constants.BATCH_SIZE == layout.BATCH_SIZE
