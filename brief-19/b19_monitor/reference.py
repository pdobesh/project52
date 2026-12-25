"""Loading of the reference summary ``reference-summary-v1.json``.

Shape (schema ``b19-reference-summary/v1``), written by ``b19_score.build_reference``:

* ``taskset_sha256``, ``artefact_sha256``, ``model_id``, ``synthetic``
* ``n_all``, ``n_fit``, ``n_monitor``, ``batch_size``
* ``x_sorted``: {"x_01": [all values, ascending], ..., "x_10": [...]}
* ``x_mean``, ``x_sd``, ``batch_mean_min``, ``batch_mean_max``: {"x_01": number, ...}
* ``service_counts``: {service: count}
* ``zero_or_missing``, ``n_cells``: integers
* ``p_max_sorted``: [values of the ``monitor`` part, ascending]
* ``pred_counts``: six counts of the ``monitor`` part in the order of ``constants.CLASSES``
* ``errors``, ``n_labelled``: integers of the ``monitor`` part
* ``p_max_batch_mean_min``, ``p_max_batch_mean_max``: lowest and highest ``p_max`` mean of
  blocks of ``batch_size`` rows (read by the baseline ``static-limit`` only)

``load_reference`` returns ``x_sorted`` and ``p_max_sorted`` as numpy arrays.
"""

import json
import math
from pathlib import Path

import numpy as np

from . import canonical, constants

_PER_FEATURE = ("x_sorted", "x_mean", "x_sd", "batch_mean_min", "batch_mean_max")
_REQUIRED = _PER_FEATURE + (
    "schema",
    "artefact_sha256",
    "service_counts",
    "zero_or_missing",
    "n_cells",
    "p_max_sorted",
    "pred_counts",
    "errors",
    "n_labelled",
)


def check_reference(data: dict) -> None:
    """Raise ``ValueError`` when the summary does not have the documented shape."""
    missing = [key for key in _REQUIRED if key not in data]
    if missing:
        raise ValueError(f"reference summary lacks {', '.join(sorted(missing))}")
    if data["schema"] != constants.REFERENCE_SCHEMA:
        raise ValueError("reference summary has an unknown schema")
    for key in _PER_FEATURE:
        if not set(constants.FEATURES) <= set(data[key]):
            raise ValueError(f"{key} must have one entry per signal feature")
    for name in constants.FEATURES:
        if len(data["x_sorted"][name]) < 2:
            raise ValueError("x_sorted is too short")
        if not (math.isfinite(data["x_sd"][name]) and data["x_sd"][name] > 0):
            raise ValueError("x_sd must be positive")
    if len(data["pred_counts"]) != len(constants.CLASSES):
        raise ValueError("pred_counts must have one count per class")
    if not len(data["p_max_sorted"]) or not data["service_counts"]:
        raise ValueError("p_max_sorted and service_counts must not be empty")
    if not 0 <= data["errors"] <= data["n_labelled"] or data["n_labelled"] <= 0:
        raise ValueError("errors and n_labelled are inconsistent")


def load_reference(path, expected_sha256=None) -> dict:
    """Read the bytes once, check the hash, then parse the same bytes."""
    raw = Path(path).read_bytes()
    actual = canonical.sha256_hex(raw)
    if expected_sha256 is not None and actual != expected_sha256:
        raise ValueError(f"reference hash mismatch: expected {expected_sha256}, got {actual}")
    data = json.loads(raw)
    check_reference(data)
    data["x_sorted"] = {k: np.asarray(v, dtype=np.float64) for k, v in data["x_sorted"].items()}
    data["p_max_sorted"] = np.asarray(data["p_max_sorted"], dtype=np.float64)
    data["sha256"] = actual
    return data
