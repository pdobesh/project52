import json

import numpy as np
import pytest

from b19_monitor.constants import CLASSES, FEATURES
from b19_score import train_standin as ts


def make_reference(n=1500, seed=5):
    rng = np.random.default_rng(seed)
    centres = rng.standard_normal((len(CLASSES), len(FEATURES)))
    cls = rng.integers(0, len(CLASSES), n)
    x = np.round(centres[cls] + rng.standard_normal((n, len(FEATURES))), 6)
    tasks, labels = [], []
    for i in range(n):
        task = {"task_id": f"{i:016x}", "group_id": f"{i + 7:016x}"}
        task.update({f: float(x[i, j]) for j, f in enumerate(FEATURES)})
        tasks.append(task)
        labels.append({"task_id": task["task_id"], "label_observed": CLASSES[cls[i]], "fault_class": "ignored"})
    return tasks, labels


@pytest.fixture(scope="module")
def data():
    return make_reference()


@pytest.fixture(scope="module")
def model(data):
    return ts.train(*data)


def test_model_shape_and_split(data, model):
    assert model["classes"] == list(CLASSES) and model["features"] == list(FEATURES)
    assert np.array(model["coef"]).shape == (6, 10) and len(model["intercept"]) == 6
    assert model["n_fit"] == sum(1 for t in data[0] if int(t["group_id"], 16) % 5 == 0)


def test_columns_sum_to_zero(model):
    w = np.column_stack([np.array(model["coef"]), model["intercept"]])
    assert np.abs(w.sum(axis=0)).max() <= 4e-6


def test_gradient_small_at_solution(data):
    tasks, labels = data
    x = np.array([[t[f] for f in FEATURES] for t in tasks])
    mean, scale = ts.standardisation(x)
    z = np.column_stack([(x - mean) / scale, np.ones(len(x))])
    y = np.eye(6)[[CLASSES.index(row["label_observed"]) for row in labels]]
    weights, iterations = ts.newton(z, y)
    assert iterations <= ts.MAX_ITER
    assert np.abs(ts.objective(weights, z, y)[1]).max() <= ts.GRAD_TOL


def test_row_order_does_not_change_coefficients(data, model):
    other = ts.train(data[0][::-1], data[1])
    assert other["coef"] == model["coef"] and other["intercept"] == model["intercept"]


def test_save_is_deterministic(tmp_path, data, model):
    first = ts.save(model, tmp_path / "a.json")
    second = ts.save(ts.train(*data), tmp_path / "b.json")
    assert first == second
    raw = (tmp_path / "a.json").read_bytes()
    assert raw.endswith(b"\n") and b"\r" not in raw
    assert json.loads(raw)["coef"] == model["coef"]


def test_one_iteration_is_not_enough(data):
    with pytest.raises(ts.TrainingError):
        ts.train(*data, max_iter=1)


def test_zero_deviation_is_an_error(data):
    tasks = [dict(t, x_03=1.0) for t in data[0]]
    with pytest.raises(ts.TrainingError):
        ts.train(tasks, data[1])


def test_unknown_label_in_fit_part_is_an_error(data):
    labels = [dict(row, label_observed="unseen") for row in data[1]]
    with pytest.raises(ts.TrainingError):
        ts.train(data[0], labels)
