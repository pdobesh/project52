"""The stand-in triage model: a multinomial logistic model read from JSON coefficients.

The scorer does not train, sees no label and has no fallback rules: a model whose hash or
shape is wrong stops the run before any line is written.
"""

import hashlib
import json
from pathlib import Path

import numpy as np

from . import canonical, constants


def check_model(model: dict) -> None:
    """Raise ``ValueError`` when the model does not have the expected shape."""
    if model.get("schema") != constants.MODEL_SCHEMA:
        raise ValueError("model has an unknown schema")
    if tuple(model.get("classes", ())) != constants.CLASSES:
        raise ValueError("model classes differ from the class table")
    if tuple(model.get("features", ())) != constants.FEATURES:
        raise ValueError("model features differ from x_01 to x_10")
    n_classes, n_features = len(constants.CLASSES), len(constants.FEATURES)
    shapes = {
        "mean": (n_features,),
        "scale": (n_features,),
        "coef": (n_classes, n_features),
        "intercept": (n_classes,),
    }
    for key, shape in shapes.items():
        value = np.asarray(model.get(key), dtype=np.float64)
        if value.shape != shape or not np.isfinite(value).all():
            raise ValueError(f"model field {key} has a wrong shape or a non-finite number")
    if not (np.asarray(model["scale"], dtype=np.float64) > 0).all():
        raise ValueError("model scale must be positive")


def load_model(path, expected_sha256=None) -> dict:
    """Read the bytes once, check the hash, then parse the same bytes."""
    raw = Path(path).read_bytes()
    actual = canonical.sha256_hex(raw)
    if expected_sha256 is not None and actual != expected_sha256:
        raise ValueError(f"model hash mismatch: expected {expected_sha256}, got {actual}")
    model = json.loads(raw)
    check_model(model)
    model["sha256"] = actual
    return model


def predict(model: dict, x) -> tuple:
    """Class indices and highest probabilities for an (n, 10) array of raw features."""
    x = np.asarray(x, dtype=np.float64)
    if x.ndim != 2 or x.shape[1] != len(constants.FEATURES) or not np.isfinite(x).all():
        raise ValueError("features must be a finite (n, 10) array")
    z = (x - np.asarray(model["mean"])) / np.asarray(model["scale"])
    logits = z @ np.asarray(model["coef"], dtype=np.float64).T + np.asarray(model["intercept"])
    logits -= logits.max(axis=1, keepdims=True)
    p = np.exp(logits)
    p /= p.sum(axis=1, keepdims=True)
    # argmax takes the first of equal values, so a tie goes to the earlier class.
    index = p.argmax(axis=1)
    return index, p[np.arange(len(p)), index]


def request_id(taskset_id: str, task_id: str) -> str:
    return hashlib.sha256(f"{taskset_id}/request/{task_id}".encode()).hexdigest()[:16]


def score_tasks(model: dict, tasks, taskset_id: str) -> list:
    """``inference-log-v1`` request lines for task lines, in the order of the tasks."""
    tasks = list(tasks)
    if not tasks:
        return []
    values = []
    for task in tasks:
        row = [task.get(name) for name in constants.FEATURES]
        if any(isinstance(v, bool) or not isinstance(v, (int, float)) for v in row):
            raise ValueError("a task line lacks a numeric feature")
        values.append(row)
    index, p_max = predict(model, values)
    lines = []
    for task, k, p in zip(tasks, index, p_max):
        line = {name: task[name] for name in constants.FEATURES + constants.FINGERPRINTS}
        line.update(
            request_id=request_id(taskset_id, task["task_id"]),
            occurred_at=task["ts"],
            source=constants.SOURCE,
            model_id=model["model_id"],
            executed_version=model["executed_version"],
            artefact_sha256=model["sha256"],
            task_id=task["task_id"],
            service=task["service"],
            pred=constants.CLASSES[int(k)],
            p_max=round(float(p), 6),
            fallback=False,
            latency_ms=0,
            synthetic=True,
        )
        lines.append(line)
    return lines
