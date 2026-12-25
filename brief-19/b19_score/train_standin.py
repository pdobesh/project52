"""Stand-in triage model: multinomial logistic regression on x_01..x_10, fitted by Newton's method.

No randomness. The model is plain JSON; `save` writes it canonically and returns the hash of the file
bytes (`artefact_sha256`).
"""

import math
from pathlib import Path

import numpy as np

from b19_monitor import canonical
from b19_monitor.constants import CLASSES, FEATURES

SCHEMA = "b19-standin/v1"
MODEL_ID = "b19-standin"
EXECUTED_VERSION = "1"
L2 = 0.0001
FIT_MODULUS = 5
SPLIT_RULE = "fit if int(group_id, 16) mod 5 = 0, else monitor"
MAX_ITER = 50
MAX_HALVINGS = 20
GRAD_TOL = 1e-12


class TrainingError(RuntimeError):
    pass


def is_fit_row(task):
    return int(task["group_id"], 16) % FIT_MODULUS == 0


def labels_by_task(labels):
    """task_id -> label_observed. Every other field of a label line is dropped here."""
    out = {}
    for row in labels:
        task_id = row["task_id"]
        if task_id in out:
            raise TrainingError("duplicate label for a task")
        out[task_id] = row["label_observed"]
    return out


def _round6(values):
    # "+ 0.0" turns -0.0 into 0.0
    return [round(float(v), 6) + 0.0 for v in values]


def _log_softmax(scores):
    shifted = scores - scores.max(axis=1, keepdims=True)
    return shifted - np.log(np.exp(shifted).sum(axis=1, keepdims=True))


def standardisation(x):
    """Mean and standard deviation (divisor n) per column, both rounded to 6 places."""
    n = x.shape[0]
    mean, scale = [], []
    for column in x.T.tolist():
        m = math.fsum(column) / n
        s = math.sqrt(math.fsum((v - m) ** 2 for v in column) / n)
        mean.append(m)
        scale.append(s)
    mean, scale = _round6(mean), _round6(scale)
    if any(s <= 0.0 for s in scale):
        raise TrainingError("a feature has zero standard deviation")
    return mean, scale


def objective(weights, z, y):
    """J(W) and its gradient. `z` carries the constant column; the constant is penalised too."""
    n = z.shape[0]
    log_p = _log_softmax(z @ weights.T)
    value = -float((y * log_p).sum()) / n + 0.5 * L2 * float((weights ** 2).sum())
    grad = (np.exp(log_p) - y).T @ z / n + L2 * weights
    return value, grad


def newton(z, y, max_iter=MAX_ITER):
    """Minimise J from the zero matrix. Returns (weights, iterations)."""
    n, d = z.shape
    k = y.shape[1]
    weights = np.zeros((k, d))
    value, grad = objective(weights, z, y)
    for iteration in range(max_iter + 1):
        if float(np.abs(grad).max()) <= GRAD_TOL:
            return weights, iteration
        if iteration == max_iter:
            break
        p = np.exp(_log_softmax(z @ weights.T))
        hessian = np.empty((k * d, k * d))
        for a in range(k):
            for b in range(a, k):
                factor = p[:, a] * ((1.0 if a == b else 0.0) - p[:, b])
                block = (z * factor[:, None]).T @ z / n
                if a == b:
                    block = block + L2 * np.eye(d)
                hessian[a * d:(a + 1) * d, b * d:(b + 1) * d] = block
                hessian[b * d:(b + 1) * d, a * d:(a + 1) * d] = block.T
        step = np.linalg.solve(hessian, grad.ravel()).reshape(k, d)
        length = 1.0
        for _ in range(MAX_HALVINGS + 1):
            candidate = weights - length * step
            new_value, new_grad = objective(candidate, z, y)
            if new_value <= value + 1e-12:
                break
            length *= 0.5
        else:
            raise TrainingError("step halving did not decrease the objective")
        weights, value, grad = candidate, new_value, new_grad
    raise TrainingError("Newton's method did not converge")


def train(tasks, labels, taskset_sha256=None, max_iter=MAX_ITER):
    """Fit on the `fit` part of the reference rows, in file order."""
    observed = labels_by_task(labels)
    fit = [t for t in tasks if is_fit_row(t)]
    if not fit:
        raise TrainingError("no rows in the fit part")
    x = np.array([[t[f] for f in FEATURES] for t in fit], dtype=np.float64)
    if not np.isfinite(x).all():
        raise TrainingError("a feature value is not finite")
    y = np.zeros((len(fit), len(CLASSES)))
    for i, task in enumerate(fit):
        label = observed.get(task["task_id"])
        if label not in CLASSES:
            raise TrainingError("a fit row has no label or a label outside the six classes")
        y[i, CLASSES.index(label)] = 1.0
    mean, scale = standardisation(x)
    z = np.column_stack([(x - np.array(mean)) / np.array(scale), np.ones(len(fit))])
    weights, _ = newton(z, y, max_iter=max_iter)
    return {
        "schema": SCHEMA,
        "model_id": MODEL_ID,
        "executed_version": EXECUTED_VERSION,
        "classes": list(CLASSES),
        "features": list(FEATURES),
        "mean": mean,
        "scale": scale,
        "coef": [_round6(row[:-1]) for row in weights],
        "intercept": _round6(weights[:, -1]),
        "l2": L2,
        "n_fit": len(fit),
        "split_rule": SPLIT_RULE,
        "taskset_sha256": taskset_sha256,
        "synthetic": True,
    }


def model_bytes(model):
    return canonical.dumps_line({k: v for k, v in model.items() if k != "sha256"})


def save(model, path):
    data = model_bytes(model)
    Path(path).write_bytes(data)
    return canonical.sha256_hex(data)
