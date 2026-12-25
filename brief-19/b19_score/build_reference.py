"""Reference summary of the monitor (shape documented in `b19_monitor.reference`).

Model-free statistics come from all reference rows. `p_max`, the prediction mix and the error rate
come from the `monitor` part only, which the model has not seen. The summary holds separate sorted
columns and counts: no rows, no labels per row and no IDs.
"""

import math
from pathlib import Path

from b19_monitor import canonical, constants, scorer

from . import train_standin

# The request_id of the scored reference rows is dropped, so any name will do.
_SCORING_ID = "reference"


def _round6(value):
    return round(float(value), 6) + 0.0


def build(tasks, labels, model):
    tasks = list(tasks)
    size = constants.BATCH_SIZE
    if not tasks or len(tasks) % size:
        raise ValueError(f"reference rows must be a positive multiple of {size}")
    observed = train_standin.labels_by_task(labels)
    model_sha = model.get("sha256") or canonical.sha256_hex(train_standin.model_bytes(model))
    lines = scorer.score_tasks(dict(model, sha256=model_sha), tasks, _SCORING_ID)
    monitor_part = [i for i, t in enumerate(tasks) if not train_standin.is_fit_row(t)]
    if not monitor_part:
        raise ValueError("no rows in the monitor part")

    x_sorted, x_mean, x_sd, low, high = {}, {}, {}, {}, {}
    zero_or_missing = 0
    n = len(tasks)
    for name in constants.FEATURES:
        column = [float(t[name]) for t in tasks]
        if not all(math.isfinite(v) for v in column):
            raise ValueError("a feature value is not finite")
        zero_or_missing += sum(1 for v in column if v == 0.0)
        mean = math.fsum(column) / n
        x_mean[name] = _round6(mean)
        x_sd[name] = _round6(math.sqrt(math.fsum((v - mean) ** 2 for v in column) / (n - 1)))
        blocks = [math.fsum(column[i:i + size]) / size for i in range(0, n, size)]
        low[name], high[name] = _round6(min(blocks)), _round6(max(blocks))
        x_sorted[name] = sorted(column)

    services = {}
    for t in tasks:
        services[t["service"]] = services.get(t["service"], 0) + 1
    p_max = [line["p_max"] for line in lines]
    p_blocks = [math.fsum(p_max[i:i + size]) / size for i in range(0, n, size)]
    pred_counts = [0] * len(constants.CLASSES)
    errors = 0
    for i in monitor_part:
        pred = lines[i]["pred"]
        pred_counts[constants.CLASSES.index(pred)] += 1
        task_id = tasks[i]["task_id"]
        if task_id not in observed:
            raise ValueError("a reference row has no label")
        errors += pred != observed[task_id]

    return {
        "schema": constants.REFERENCE_SCHEMA,
        "taskset_sha256": model["taskset_sha256"],
        "artefact_sha256": model_sha,
        "model_id": model["model_id"],
        "synthetic": True,
        "n_all": n,
        "n_fit": n - len(monitor_part),
        "n_monitor": len(monitor_part),
        "batch_size": size,
        "x_sorted": x_sorted,
        "x_mean": x_mean,
        "x_sd": x_sd,
        "batch_mean_min": low,
        "batch_mean_max": high,
        "service_counts": services,
        "zero_or_missing": zero_or_missing,
        "n_cells": n * len(constants.FEATURES),
        "p_max_sorted": sorted(p_max[i] for i in monitor_part),
        "pred_counts": pred_counts,
        "errors": int(errors),
        "n_labelled": len(monitor_part),
        "p_max_batch_mean_min": _round6(min(p_blocks)),
        "p_max_batch_mean_max": _round6(max(p_blocks)),
    }


def save(reference, path):
    data = canonical.dumps_line({k: v for k, v in reference.items() if k != "sha256"})
    Path(path).write_bytes(data)
    return canonical.sha256_hex(data)
