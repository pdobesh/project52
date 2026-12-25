import datetime

import numpy as np
import pytest

from b19_monitor import canonical, constants, monitor, reference as reference_module, scorer
from b19_score import build_reference, calibrate, drill_log, offline, train_standin

SET = "test-set"
SHA = "a" * 64
STREAMS, BATCHES, TARGET = 8, 30, 3


def make_batch(rng, centres, start, b, offset, noise=1.8):
    n = constants.BATCH_SIZE
    cls = rng.integers(0, 6, n)
    x = np.round(centres[cls] + noise * rng.standard_normal((n, 10)), 6)
    f = np.round(rng.standard_normal((n, 6)), 6)
    day = datetime.date(2027, 1, 4) + datetime.timedelta(days=start + b)
    tasks, labels = [], []
    for i in range(n):
        task_id = f"{offset + b * n + i:016x}"
        task = {"task_id": task_id, "group_id": task_id, "service": f"s{int(rng.integers(0, 4))}",
                "ts": f"{day.isoformat()}T{i // 10:02d}:{6 * (i % 10):02d}:00Z"}
        task.update({name: float(x[i, j]) for j, name in enumerate(constants.FEATURES)})
        task.update({name: float(f[i, j]) for j, name in enumerate(constants.FINGERPRINTS)})
        tasks.append(task)
        labels.append({"task_id": task_id, "label_observed": constants.CLASSES[cls[i]]})
    return tasks, labels


@pytest.fixture(scope="module")
def world(tmp_path_factory):
    rng = np.random.default_rng(11)
    centres = 1.2 * rng.standard_normal((6, 10))
    tasks, labels = [], []
    for b in range(20):
        more_tasks, more_labels = make_batch(rng, centres, -100, b, 10 ** 9)
        tasks += more_tasks
        labels += more_labels
    folder = tmp_path_factory.mktemp("plan")
    train_standin.save(train_standin.train(tasks, labels, taskset_sha256=SHA), folder / "model.json")
    model = scorer.load_model(folder / "model.json")
    sha = build_reference.save(build_reference.build(tasks, labels, model), folder / "reference.json")
    reference = reference_module.load_reference(folder / "reference.json", sha)
    # slightly noisier than the reference, so that the accuracy chart has alarms to count
    streams = [[make_batch(rng, centres, 0, b, s * 10 ** 6, noise=1.95) for b in range(BATCHES)]
               for s in range(STREAMS)]
    return model, reference, streams


def run(world, order=None):
    model, reference, streams = world
    order = order or range(len(streams))
    return calibrate.calibrate((streams[s] for s in order), model, reference, SET, SHA,
                               rng=np.random.default_rng(1), target=TARGET, draws=50)


@pytest.fixture(scope="module")
def result(world):
    return run(world)


def test_reference_summary(world):
    reference = world[1]
    assert reference["n_all"] == reference["n_fit"] + reference["n_monitor"] == 4000
    assert reference["n_labelled"] == reference["n_monitor"] == len(reference["p_max_sorted"])
    assert sum(reference["pred_counts"]) == reference["n_monitor"]
    assert np.all(np.diff(reference["x_sorted"]["x_01"]) >= 0)
    assert reference["artefact_sha256"] == world[0]["sha256"]


def test_cusum_limit_control_values():
    assert calibrate.cusum_h(0.0015) == pytest.approx(7.46, abs=0.02)
    assert calibrate.cusum_h(0.003) < calibrate.cusum_h(0.0015)


def test_pass_probability_table():
    for rate, alarms, streams, both in ((0.002, 0.999, 0.995, 0.995), (0.003, 0.978, 0.952, 0.949),
                                        (0.005, 0.706, 0.627, 0.601), (0.010, 0.030, 0.029, 0.019)):
        assert calibrate.pass_probability(rate) == pytest.approx((alarms, streams, both), abs=6e-4)


def test_expected_pass_of_the_target():
    rule_alarms, _, both = calibrate.expected_pass(5, 1800)
    assert (rule_alarms, both) == pytest.approx((0.920, 0.883), abs=2e-3)


@pytest.mark.parametrize("curve, expected", [
    ([0, 4, 5, 5, 5, 9], (3, "plateau", False)),
    ([0, 5, 5, 5, 5, 9], (2, "plateau", False)),
    ([0, 3, 4, 6, 9], (2, "jump", False)),
    ([5, 5, 6], (0, "plateau", True)),
    ([0, 4, 5], (2, "plateau", True)),
])
def test_selection(curve, expected):
    assert calibrate.select(curve) == expected


@pytest.mark.parametrize("curve", [[6, 7], [0, 4], [0, 5, 4, 9]])
def test_selection_errors(curve):
    with pytest.raises(calibrate.CalibrationError):
        calibrate.select(curve)


@pytest.mark.parametrize("split", ["control_b", "drift", "demo"])
def test_other_splits_are_refused_before_any_file_is_opened(split, tmp_path):
    with pytest.raises(calibrate.CalibrationError):
        calibrate.load(split, 30, folder=tmp_path / "absent")


def test_counts_equal_a_direct_run_of_the_monitor(world, result):
    thresholds, report = result
    model, reference, streams = world
    loaded = dict(thresholds, sha256=canonical.sha256_hex(canonical.dumps_line(thresholds)))
    alarms = [row for batches in streams
              for row in offline.run_stream(iter(batches), model, reference, loaded, SET)[0]]
    for name in constants.MONITORS:
        assert sum(row["monitor"] == name for row in alarms) == report[name]["alarms"]
        assert report[name]["alarms"] <= TARGET


def test_thresholds_are_loadable_and_repeatable(world, result, tmp_path):
    thresholds = result[0]
    data = canonical.dumps_line(thresholds)
    assert canonical.dumps_line(run(world)[0]) == data
    assert canonical.dumps_line(run(world, order=range(STREAMS - 1, -1, -1))[0]) == data
    (tmp_path / "t.json").write_bytes(data)
    loaded = monitor.load_thresholds(tmp_path / "t.json")
    assert loaded["reference_summary_sha256"] == world[1]["sha256"]
    assert loaded["n_batches"] == STREAMS * BATCHES


def test_labels_of_the_last_batches_are_never_used(world):
    model, _, streams = world
    batches = [(t, lab if b < 2 else []) for b, (t, lab) in enumerate(streams[0][:5])]
    due = [rows for _, _, rows in offline.scored_batches(batches, model, SET)]
    assert [len(rows) for rows in due] == [0, 0, 0, 200, 200]


def test_uncommitted_change_is_refused(monkeypatch):
    monkeypatch.setattr(calibrate, "_git", lambda brief, *a: " M brief-19/b19_score/calibrate.py\n")
    with pytest.raises(calibrate.CalibrationError):
        calibrate.clean_commit()


def test_drill_log_lines():
    alarm = {"monitor": "accuracy", "batch": 7, "channel": "error_rate", "statistic": 4.0}
    data = drill_log.log_bytes({"b": [alarm], "a": [dict(alarm, batch=9), alarm]})
    assert data.splitlines()[0] == b'{"batch":7,"channel":"error_rate","monitor":"accuracy","stream_id":"a"}'
    assert data.count(b"\n") == 3
