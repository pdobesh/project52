"""The two keys of a question, their bands and the reasons to drop a candidate (phase 5).

The reference value is what reference.py returns on the table, the mistake value what naive.py
returns. Half-widths live in bands.yaml and nowhere else.
"""

import math
from pathlib import Path

import yaml

BANDS = yaml.safe_load((Path(__file__).with_name("bands.yaml")).read_text(encoding="utf-8"))
MIN_REFERENCE = {"duplicate_leakage": 0.60}  # below it a coin toss would fall into the band


def _header(table):
    """Column names of a table given as CSV text or bytes, or as a DataFrame."""
    if isinstance(table, (str, bytes)):
        text = table.decode("ascii") if isinstance(table, bytes) else table
        return text.split("\n", 1)[0].split(",")
    return list(table.columns)


def variant_of(family, tables):
    if family == "trap_free" and "on_time" in _header(tables["shipments"]):
        return "share"
    return None


def half_width(family, reference, variant=None):
    entry = BANDS[family]
    entry = entry.get("variants", {}).get(variant, entry)
    if entry["kind"] == "abs":
        return float(entry["t"])
    if entry["kind"] == "rel":
        return round(entry["t"] * abs(reference), 6)
    raise ValueError(f"unknown kind of band {entry['kind']!r}")


def _finite(value):
    return (isinstance(value, (int, float)) and not isinstance(value, bool)
            and math.isfinite(value))


def _band(value, t):
    return round(value - t, 6), round(value + t, 6)


def make_labels(module, reference_vars, naive_vars, tables, truth):
    """(label fields of S5 without task_id, None), or (None, reason the candidate is dropped)."""
    family, mistake_name = module.FAMILY, module.MISTAKE_NAME
    reference = reference_vars.get("answer")
    if not _finite(reference):
        return None, "reference_undefined"
    reference = round(float(reference), 6)
    if reference < MIN_REFERENCE.get(family, -math.inf):
        return None, "chance_in_band"
    t = half_width(family, reference, variant_of(family, tables))
    low, high = _band(reference, t)
    labels = {
        "family": family, "reference_value": reference, "band_low": low, "band_high": high,
        "mistake_name": mistake_name, "mistake_value": None, "mistake_low": None,
        "mistake_high": None, "expected_finding": truth["expected_finding"],
    }
    if mistake_name is None:
        return labels, None
    mistake = naive_vars.get("answer")
    if not _finite(mistake):
        return None, "mistake_undefined"
    mistake = round(float(mistake), 6)
    if round(abs(mistake - reference), 6) < round(3 * t, 6):
        return None, "gap_too_small"
    labels["mistake_value"] = mistake
    labels["mistake_low"], labels["mistake_high"] = _band(mistake, t)
    return labels, None
