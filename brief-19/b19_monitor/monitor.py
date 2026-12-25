"""The function shared by the offline run and the Lambda: one batch in, new state and alarms out.

It knows no stream ID, drill run ID or clock; the caller adds those.

``process_batch(batch_no, rows, label_rows, state, thresholds, reference)`` runs two parts
that calibration can call on their own:

``batch_statistics(batch_no, rows, label_rows, pending, reference)`` -> dict, independent of
any limit::

    {"batch": b, "n_rows": n, "skipped": bool,
     "data": {channel: {detector: {"statistic", "p_value", "direction"}}},   # ks, chi2
     "z": {feature: standardised batch mean},                                 # CUSUM input
     "detail_feature": feature with most zeros or missing values, or None,
     "prediction": {channel: {detector: {...}}},
     "accuracy": {"labelled_batch": b - 3, "errors": e, "rows": m} or None,
     "counters": {name: increment},
     "pending": the list for the next state}

``decide(statistics, sums, thresholds, reference)`` -> ``(new_sums, alarms)`` with
``sums = {"cusum": {feature: [s_plus, s_minus]}, "accuracy_sum": s}``; it applies the
limits and resets the sums of a monitor that alarmed.

Thresholds are the content of ``thresholds-v1.json`` (schema ``b19-thresholds/v1``) plus the
key ``sha256``: ``monitors.data-drift`` has ``test_limit`` (-ln p), ``cusum_limit`` and
``cusum_k``; ``monitors.prediction-drift`` has ``test_limit``; ``monitors.accuracy`` has
``cusum_limit``, ``p0`` and ``p1`` (None: from the reference, and p0 + 0.10).
"""

import json
import math
from datetime import datetime
from pathlib import Path

import numpy as np

from . import canonical, constants, detectors

ACCURACY_RISE = 0.10
COUNTERS = (
    "partial",
    "skipped",
    "missing_values",
    "unknown_category",
    "labels_unmatched",
    "labels_missing",
)


def _with_hash(thresholds: dict) -> dict:
    return dict(thresholds, sha256=canonical.sha256_hex(canonical.dumps_line(thresholds)))


# Uncalibrated limits of the brief; for tests and the demo only.
DEFAULT_THRESHOLDS = _with_hash(
    {
        "schema": constants.THRESHOLDS_SCHEMA,
        "monitors": {
            "data-drift": {
                "test_limit": round(-math.log(0.000125), 6),
                "cusum_limit": 7.7,
                "cusum_k": 0.5,
            },
            "prediction-drift": {"test_limit": round(-math.log(0.0015), 6)},
            "accuracy": {"cusum_limit": 6.0, "p0": None, "p1": None},
        },
    }
)


def load_thresholds(path, expected_sha256=None) -> dict:
    """Read the bytes once, check the hash, then parse the same bytes."""
    raw = Path(path).read_bytes()
    actual = canonical.sha256_hex(raw)
    if expected_sha256 is not None and actual != expected_sha256:
        raise ValueError(f"thresholds hash mismatch: expected {expected_sha256}, got {actual}")
    thresholds = json.loads(raw)
    if thresholds.get("schema") != constants.THRESHOLDS_SCHEMA:
        raise ValueError("thresholds have an unknown schema")
    if set(thresholds.get("monitors", ())) != set(constants.MONITORS):
        raise ValueError("thresholds must name the three monitors")
    thresholds["sha256"] = actual
    return thresholds


def initial_state(thresholds: dict, reference: dict) -> dict:
    return {
        "schema": constants.STATE_SCHEMA,
        "next_batch": 0,
        "thresholds_sha256": thresholds["sha256"],
        "reference_sha256": reference["sha256"],
        "cusum": {name: [0.0, 0.0] for name in constants.FEATURES},
        "accuracy_sum": 0.0,
        "labelled_batches": 0,
        "pending": [],
        "counters": {name: 0 for name in COUNTERS},
    }


def dump_state(state: dict) -> bytes:
    """State as bytes with full float precision (shortest text that reads back unchanged)."""
    text = json.dumps(
        state, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
    )
    return text.encode("utf-8") + b"\n"


def number_or_none(row: dict, name: str):
    """A finite number, or None for a missing value; anything else is an error."""
    value = row.get(name)
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{name} must be a number")
    return float(value) if math.isfinite(value) else None


def _time(text: str) -> datetime:
    return datetime.fromisoformat(text)


def _count(values) -> dict:
    counts = {}
    for value in values:
        key = value if isinstance(value, str) else detectors.OTHER
        counts[key] = counts.get(key, 0) + 1
    return counts


def pred_reference_counts(reference: dict) -> dict:
    return dict(zip(constants.CLASSES, reference["pred_counts"], strict=True))


def _check_rows(rows, pending, reference) -> None:
    seen = {rid for entry in pending for rid in entry["preds"]}
    for row in rows:
        rid = row.get("request_id")
        if not isinstance(rid, str) or rid in seen:
            raise ValueError("request_id is missing or used twice")
        seen.add(rid)
        if row.get("artefact_sha256") != reference["artefact_sha256"]:
            raise ValueError("a row was scored by another model than the reference")
        if not isinstance(row.get("pred"), str):
            raise ValueError("a row lacks pred")


def _labels(batch_no, rows, label_rows, pending, counters):
    """Join the labels with the predictions of batch ``batch_no - LABEL_DELAY``."""
    due = batch_no - constants.LABEL_DELAY
    preds, newer = {}, {row["request_id"] for row in rows}
    previous_last = None
    for entry in pending:
        if entry["batch"] == due:
            preds = entry["preds"]
        elif entry["batch"] > due:
            newer.update(entry["preds"])
        if entry["batch"] == batch_no - 1:
            previous_last = entry["last_occurred_at"]
    last = max((_time(row["occurred_at"]) for row in rows), default=None)

    labelled, errors = set(), 0
    for label in label_rows:
        rid = label["request_id"]
        at = _time(label["labelled_at"])
        if last is not None and at > last:
            raise ValueError("a label is dated after the batch that would use it")
        if previous_last is not None and at <= _time(previous_last):
            raise ValueError("a label was already due for an earlier batch")
        if rid in newer:
            raise ValueError(f"a label came earlier than {constants.LABEL_DELAY} batches")
        if rid not in preds:
            counters["labels_unmatched"] += 1
            continue
        if rid in labelled:
            raise ValueError("two labels for one request")
        labelled.add(rid)
        errors += preds[rid] != label["label_observed"]

    counters["labels_missing"] += len(preds) - len(labelled)
    if not labelled:
        return None
    return {"labelled_batch": due, "errors": errors, "rows": len(labelled)}


def _result(statistic, p_value, direction=None) -> dict:
    return {"statistic": statistic, "p_value": p_value, "direction": direction}


def _direction(values, reference_mean) -> str:
    return "up" if math.fsum(values) / len(values) >= reference_mean else "down"


def batch_statistics(batch_no, rows, label_rows, pending, reference) -> dict:
    """Everything that does not depend on a limit. See the module docstring."""
    rows = list(rows)
    _check_rows(rows, pending, reference)
    n = len(rows)
    counters = {name: 0 for name in COUNTERS}
    out = {
        "batch": batch_no,
        "n_rows": n,
        "skipped": n < constants.MIN_VALUES,
        "data": {},
        "z": {},
        "detail_feature": None,
        "prediction": {},
    }
    counters["partial"] = int(0 < n < constants.BATCH_SIZE)
    counters["skipped"] = int(out["skipped"])

    columns, bad = {}, {}
    for name in constants.FEATURES:
        values = [number_or_none(row, name) for row in rows]
        columns[name] = [v for v in values if v is not None]
        counters["missing_values"] += n - len(columns[name])
        bad[name] = n - len(columns[name]) + sum(v == 0.0 for v in columns[name])
    p_max = [v for v in (number_or_none(row, "p_max") for row in rows) if v is not None]
    services = _count(row.get("service") for row in rows)
    preds = _count(row["pred"] for row in rows)
    counters["unknown_category"] = sum(
        count for key, count in services.items() if key not in reference["service_counts"]
    ) + sum(count for key, count in preds.items() if key not in constants.CLASSES)

    if not out["skipped"]:
        for name in constants.FEATURES:
            values = columns[name]
            if len(values) < constants.MIN_VALUES:
                continue
            distance, p_value = detectors.ks_test(reference["x_sorted"][name], values)
            mean = reference["x_mean"][name]
            out["data"][name] = {"ks": _result(distance, p_value, _direction(values, mean))}
            out["z"][name] = detectors.standardised_mean(values, mean, reference["x_sd"][name])
        statistic, p_value = detectors.chi2_mix(services, reference["service_counts"])
        out["data"]["service"] = {"chi2": _result(statistic, p_value)}
        statistic, p_value = detectors.chi2_share(
            sum(bad.values()),
            n * len(constants.FEATURES),
            reference["zero_or_missing"] / reference["n_cells"],
        )
        out["data"][constants.ZERO_CHANNEL] = {"chi2": _result(statistic, p_value)}
        if any(bad.values()):
            # max takes the first of equal counts: the lower feature number.
            out["detail_feature"] = max(constants.FEATURES, key=lambda name: bad[name])
        statistic, p_value = detectors.chi2_mix(preds, pred_reference_counts(reference))
        out["prediction"]["pred_mix"] = {"chi2": _result(statistic, p_value)}
        if len(p_max) >= constants.MIN_VALUES:
            ref = reference["p_max_sorted"]
            distance, p_value = detectors.ks_test(ref, p_max)
            direction = _direction(p_max, float(np.mean(ref)))
            out["prediction"]["p_max"] = {"ks": _result(distance, p_value, direction)}

    out["accuracy"] = _labels(batch_no, rows, label_rows, pending, counters)
    out["counters"] = counters
    entry = {
        "batch": batch_no,
        "preds": {row["request_id"]: row["pred"] for row in rows},
        "last_occurred_at": max((row["occurred_at"] for row in rows), key=_time, default=None),
    }
    keep = batch_no - constants.LABEL_DELAY
    out["pending"] = [e for e in pending if e["batch"] > keep] + [entry]
    return out


def strongest_first(found: dict, order) -> list:
    """Channel names by strength rounded to 9 places; ties keep the order of the table."""
    return sorted(
        (name for name in order if name in found),
        key=lambda name: -round(found[name]["strength"], 9),
    )


def alarm_row(found, order, monitor_name, batch_no, n_rows, thresholds_sha256,
              detail_feature=None, labelled_batch=None):
    """One alarm row for a monitor, or None when no channel is over its limit.

    ``found`` maps a channel to the fields of its strongest detector plus ``over``.
    """
    over = [name for name in strongest_first(found, order) if found[name]["over"]]
    if not over:
        return None
    channel = over[0]
    best = found[channel]
    return {
        "schema": constants.ALARM_SCHEMA,
        "batch": batch_no,
        "data_batch": batch_no if labelled_batch is None else labelled_batch,
        "labelled_batch": labelled_batch,
        "monitor": monitor_name,
        "channel": channel,
        "detector": best["detector"],
        "statistic": best["statistic"],
        "p_value": best["p_value"],
        "limit": best["limit"],
        "strength": best["strength"],
        "direction": best["direction"],
        "channels_over": over,
        "detail_feature": detail_feature if channel == constants.ZERO_CHANNEL else None,
        "n_rows": n_rows,
        "thresholds_sha256": thresholds_sha256,
    }


def _tested(detector, result, test_limit) -> dict:
    value = detectors.surprise(result["p_value"])
    return {
        "detector": detector,
        "statistic": result["statistic"],
        "p_value": result["p_value"],
        "limit": math.exp(-test_limit),
        "strength": value / test_limit,
        "direction": result["direction"],
        "over": value > test_limit,
    }


def _charted(detector, statistic, limit, direction) -> dict:
    return {
        "detector": detector,
        "statistic": statistic,
        "p_value": None,
        "limit": limit,
        "strength": statistic / limit,
        "direction": direction,
        "over": statistic > limit,
    }


def _merge(found: dict, channel: str, candidate: dict) -> None:
    """Keep the strongest detector of a channel (the first one on a tie)."""
    current = found.get(channel)
    if current is None:
        found[channel] = candidate
        return
    over = current["over"] or candidate["over"]
    if round(candidate["strength"], 9) > round(current["strength"], 9):
        found[channel] = candidate
    found[channel]["over"] = over


def decide(statistics, sums, thresholds, reference):
    """Apply the limits to one batch; returns the new sums and at most one alarm per monitor."""
    batch_no, n_rows = statistics["batch"], statistics["n_rows"]
    limits = thresholds["monitors"]
    cusum = {name: list(pair) for name, pair in sums["cusum"].items()}
    accuracy_sum = sums["accuracy_sum"]
    alarms = []

    data = limits["data-drift"]
    found = {}
    for channel, results in statistics["data"].items():
        for detector, result in results.items():
            _merge(found, channel, _tested(detector, result, data["test_limit"]))
    for name, z in statistics["z"].items():
        s_plus, s_minus = detectors.cusum_step(*cusum[name], z, data["cusum_k"])
        cusum[name] = [s_plus, s_minus]
        direction = "up" if s_plus >= s_minus else "down"
        _merge(found, name, _charted("cusum", max(s_plus, s_minus), data["cusum_limit"], direction))
    row = alarm_row(
        found, constants.DATA_CHANNELS, "data-drift", batch_no, n_rows,
        thresholds["sha256"], detail_feature=statistics["detail_feature"],
    )
    if row:
        alarms.append(row)
        cusum = {name: [0.0, 0.0] for name in cusum}

    limit = limits["prediction-drift"]["test_limit"]
    found = {}
    for channel, results in statistics["prediction"].items():
        for detector, result in results.items():
            _merge(found, channel, _tested(detector, result, limit))
    row = alarm_row(
        found, constants.PREDICTION_CHANNELS, "prediction-drift", batch_no, n_rows,
        thresholds["sha256"],
    )
    if row:
        alarms.append(row)

    labelled = statistics["accuracy"]
    if labelled is not None:
        chart = limits["accuracy"]
        p0 = chart.get("p0")
        if p0 is None:
            p0 = reference["errors"] / reference["n_labelled"]
        p1 = chart.get("p1")
        if p1 is None:
            p1 = p0 + ACCURACY_RISE
        accuracy_sum = detectors.bernoulli_cusum_step(
            accuracy_sum, labelled["errors"], labelled["rows"], p0, p1
        )
        found = {
            "error_rate": _charted("bernoulli-cusum", accuracy_sum, chart["cusum_limit"], "up")
        }
        row = alarm_row(
            found, constants.ACCURACY_CHANNELS, "accuracy", batch_no, n_rows,
            thresholds["sha256"], labelled_batch=labelled["labelled_batch"],
        )
        if row:
            alarms.append(row)
            accuracy_sum = 0.0

    return {"cusum": cusum, "accuracy_sum": accuracy_sum}, alarms


def process_batch(batch_no, rows, label_rows, state, thresholds, reference):
    """One batch: ``(new_state, alarms)``. The given state is not changed.

    A batch already processed returns the state unchanged and no alarm; a gap is an error.
    The caller stores state and alarms in one write.
    """
    if state is None:
        state = initial_state(thresholds, reference)
    if state.get("schema") != constants.STATE_SCHEMA:
        raise ValueError("state has an unknown schema")
    if state["thresholds_sha256"] != thresholds["sha256"]:
        raise ValueError("state belongs to other thresholds")
    if state["reference_sha256"] != reference["sha256"]:
        raise ValueError("state belongs to another reference")
    bound = thresholds.get("reference_summary_sha256")
    if bound is not None and bound != reference["sha256"]:
        raise ValueError("thresholds were calibrated with another reference")
    if batch_no < state["next_batch"]:
        return state, []
    if batch_no > state["next_batch"]:
        raise ValueError(f"expected batch {state['next_batch']}, got {batch_no}")

    statistics = batch_statistics(batch_no, rows, label_rows, state["pending"], reference)
    sums, alarms = decide(statistics, state, thresholds, reference)
    new_state = dict(
        state,
        next_batch=batch_no + 1,
        cusum=sums["cusum"],
        accuracy_sum=sums["accuracy_sum"],
        labelled_batches=state["labelled_batches"] + (statistics["accuracy"] is not None),
        pending=statistics["pending"],
        counters={k: state["counters"][k] + statistics["counters"][k] for k in COUNTERS},
    )
    return new_state, alarms
