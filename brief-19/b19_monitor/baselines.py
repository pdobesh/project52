"""Two baselines without a model of their own: a static limit on batch means, and PSI > 0.2.

Offline only, not part of the Lambda zip. No state, no labels, no calibration. Limits come
from the reference summary; ``thresholds`` only supplies the hash written into the rows.
"""

import math

from . import constants, detectors, monitor

PSI_LIMIT = 0.2
STATIC_CHANNELS = constants.FEATURES + ("p_max",)
PSI_CHANNELS = constants.FEATURES + ("service", "pred_mix", "p_max")


def _values(rows, name) -> list:
    return [v for v in (monitor.number_or_none(row, name) for row in rows) if v is not None]


def static_bounds(reference, name) -> tuple:
    """Lowest and highest mean of the reference blocks of one channel."""
    if name == "p_max":
        return reference["p_max_batch_mean_min"], reference["p_max_batch_mean_max"]
    return reference["batch_mean_min"][name], reference["batch_mean_max"][name]


def _static(rows, reference) -> dict:
    found = {}
    for name in STATIC_CHANNELS:
        values = _values(rows, name)
        if len(values) < constants.MIN_VALUES:
            continue
        low, high = static_bounds(reference, name)
        mean = math.fsum(values) / len(values)
        centre, half = (low + high) / 2, (high - low) / 2
        if half <= 0:
            raise ValueError(f"static limits of {name} are empty")
        up = mean >= centre
        found[name] = {
            "detector": "static-limit",
            "statistic": mean,
            "p_value": None,
            "limit": high if up else low,
            "strength": abs(mean - centre) / half,
            "direction": "up" if up else "down",
            "over": mean < low or mean > high,
        }
    return found


def _numeric_cells(rows, name, reference_sorted) -> tuple:
    values = _values(rows, name)
    edges = detectors.decile_edges(reference_sorted)
    batch = detectors.bin_counts(edges, values)
    ref = detectors.bin_counts(edges, reference_sorted)
    if len(rows) > len(values):
        batch.append(len(rows) - len(values))
        ref.append(0)
    return batch, ref


def _category_cells(observed, reference_counts) -> tuple:
    names = sorted(reference_counts)
    counts = dict.fromkeys(names, 0)
    unknown = 0
    for value in observed:
        if value in counts:
            counts[value] += 1
        else:
            unknown += 1
    batch = [counts[name] for name in names]
    ref = [reference_counts[name] for name in names]
    if unknown:
        batch.append(unknown)
        ref.append(0)
    return batch, ref


def _psi(rows, reference) -> dict:
    found = {}
    for name in PSI_CHANNELS:
        if name == "service":
            cells = _category_cells(
                (row.get("service") for row in rows), reference["service_counts"]
            )
        elif name == "pred_mix":
            cells = _category_cells(
                (row.get("pred") for row in rows), monitor.pred_reference_counts(reference)
            )
        else:
            ref = reference["p_max_sorted"] if name == "p_max" else reference["x_sorted"][name]
            cells = _numeric_cells(rows, name, ref)
        value = detectors.psi(*cells)
        found[name] = {
            "detector": "psi",
            "statistic": value,
            "p_value": None,
            "limit": PSI_LIMIT,
            "strength": value / PSI_LIMIT,
            "direction": None,
            "over": value > PSI_LIMIT,
        }
    return found


def process_baselines(batch_no, rows, thresholds, reference) -> list:
    """At most one alarm row per baseline, same schema as the monitor rows."""
    rows = list(rows)
    if len(rows) < constants.MIN_VALUES:
        return []
    alarms = []
    for name, found, order in (
        ("static-limit", _static(rows, reference), STATIC_CHANNELS),
        ("psi", _psi(rows, reference), PSI_CHANNELS),
    ):
        row = monitor.alarm_row(found, order, name, batch_no, len(rows), thresholds["sha256"])
        if row:
            alarms.append(row)
    return alarms
