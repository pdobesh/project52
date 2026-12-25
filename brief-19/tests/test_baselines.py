"""PSI and the static limit."""

import copy
import json
import math

import jsonschema
import numpy as np
import pytest

from b19_monitor import baselines, constants, detectors, monitor
from test_monitor import TH, reference_tasks, schema, stream, world_reference


@pytest.fixture(scope="module")
def ref():
    return world_reference()


def test_psi_hand_table_with_an_empty_bin():
    batch, reference = [0, 30, 70], [200, 300, 500]
    expected = (
        (0.005 - 0.2) * math.log(0.005 / 0.2)
        + (0.3 - 0.3) * 0.0
        + (0.7 - 0.5) * math.log(0.7 / 0.5)
    )
    assert detectors.psi(batch, reference) == pytest.approx(expected)
    assert detectors.psi([2, 3, 5], [200, 300, 500]) == pytest.approx(0.0, abs=1e-15)


def test_psi_without_the_zero_replacement_is_infinite():
    with np.errstate(divide="ignore"):
        q, r = np.array([0.0, 1.0]), np.array([0.5, 0.5])
        assert np.isinf(np.sum((q - r) * np.log(q / r)))
    assert math.isfinite(detectors.psi([0, 10], [5, 5]))


def test_decile_edges_and_right_closed_bins():
    reference = np.arange(1.0, 101.0)
    edges = detectors.decile_edges(reference)
    assert edges.tolist() == [10.0, 20.0, 30.0, 40.0, 50.0, 60.0, 70.0, 80.0, 90.0]
    assert detectors.bin_counts(edges, [10.0])[0] == 1
    assert detectors.bin_counts(edges, [10.000001])[1] == 1
    assert detectors.bin_counts(edges, reference) == [10] * 10
    assert detectors.decile_edges(np.zeros(100)).tolist() == [0.0]


def test_edges_from_the_batch_would_hide_a_shift():
    reference = np.arange(1.0, 101.0)
    batch = reference + 100.0
    good = detectors.decile_edges(reference)
    wrong = detectors.decile_edges(batch)
    assert detectors.psi(detectors.bin_counts(good, batch), detectors.bin_counts(good, reference)) > 0.2
    assert detectors.psi(detectors.bin_counts(wrong, batch), [10] * 10) < 0.2


def _reference_blocks(size, count):
    tasks = reference_tasks()
    values = np.array([[t[name] for name in constants.FEATURES] for t in tasks])
    return [values[i * size : (i + 1) * size].mean(axis=0) for i in range(count)]


def test_reference_blocks_raise_no_static_alarm(ref):
    for block in _reference_blocks(200, 100):
        for j, name in enumerate(constants.FEATURES):
            low, high = baselines.static_bounds(ref, name)
            assert low - 1e-6 <= block[j] <= high + 1e-6


def test_limits_from_small_blocks_differ(ref):
    means = np.array(_reference_blocks(100, 100))
    assert not np.allclose(means.min(axis=0), [ref["batch_mean_min"][n] for n in constants.FEATURES])


def test_shift_raises_both_baselines(ref):
    rows = stream(n_batches=1, shift={"x_04": 1.0})[0][0]
    alarms = baselines.process_baselines(0, rows, TH, ref)
    assert [a["monitor"] for a in alarms] == ["static-limit", "psi"]
    for alarm in alarms:
        assert alarm["channel"] == "x_04"
        assert alarm["p_value"] is None and alarm["strength"] > 1
        jsonschema.validate(json.loads(json.dumps(alarm)), schema("monitor-alarm-v1.schema.json"))
    assert alarms[1]["limit"] == 0.2
    assert alarms[0]["direction"] == "up" and alarms[0]["statistic"] > alarms[0]["limit"]


def test_unknown_and_missing_have_their_own_bin(ref):
    rows = copy.deepcopy(stream(n_batches=1)[0][0])
    for row in rows[:60]:
        row["service"] = "new-service"
        row["x_02"] = None
    psi = baselines._psi(rows, ref)
    assert psi["service"]["over"] and psi["x_02"]["over"]


def test_small_batch_is_skipped(ref):
    rows = stream(n_batches=1, n=49, shift={"x_04": 3.0})[0][0]
    assert baselines.process_baselines(0, rows, TH, ref) == []


def test_no_state_and_no_labels(ref):
    rows = stream(n_batches=1, shift={"x_04": 1.0})[0][0]
    before = copy.deepcopy(rows)
    first = baselines.process_baselines(5, rows, TH, ref)
    assert first == baselines.process_baselines(5, rows, TH, ref)
    assert rows == before and first[0]["thresholds_sha256"] == monitor.DEFAULT_THRESHOLDS["sha256"]
