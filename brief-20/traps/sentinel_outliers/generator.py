"""Warehouse temperatures with real excursions and a code for a sensor that was not read."""
from __future__ import annotations

import numpy as np
import pandas as pd

from b20_traps import dictionary as dct
from b20_traps.csvout import shuffle_with_ids

FAMILY = "sentinel_outliers"
VERSION = "1"
MISTAKE_NAME = "sentinel_as_value"
KEEP = 6
FRESH = False
ROWS = {"temps": (500, 900)}
CODES = (9990, 99990)  # tenths of a degree
SPIKE_SHARE = 0.02


def draw_params(rng) -> dict:
    return {
        "n_rows": int(rng.integers(500, 901)),
        "zone_share": round(float(rng.uniform(0.40, 0.60)), 6),
        "code": CODES[int(rng.integers(len(CODES)))],
        "code_share": round(float(rng.uniform(0.02, 0.05)), 6),
        "base_c": 21.0,
        "spread_c": 1.5,
    }


def draw_tables(rng, params, effect=None) -> dict:
    n = params["n_rows"]
    base = params["base_c"] if effect is None else effect
    north = rng.permutation(n) < round(n * params["zone_share"])
    temp = rng.normal(base, params["spread_c"], n) - np.where(north, 0.0, 3.0)
    # Excursions and unread sensors are spread evenly over both zones.
    coded = np.zeros(n, bool)
    for zone in (north, ~north):
        rows = rng.permutation(np.flatnonzero(zone))
        n_spike = max(1, round(len(rows) * SPIKE_SHARE))
        n_code = max(1, round(len(rows) * params["code_share"]))
        temp[rows[:n_spike]] += rng.uniform(12.0, 18.0, n_spike)
        coded[rows[n_spike:n_spike + n_code]] = True
    raw = np.where(coded, params["code"], np.rint(temp * 10)).astype(int)
    frame = pd.DataFrame({
        "zone": np.where(north, "north", "south"),
        "probe": rng.choice(("p1", "p2"), n),
        "hour": rng.integers(0, 24, n),
        "temp_dc": raw,
    })
    return {"temps": shuffle_with_ids(rng, frame, "row_id")}


def describe(params):
    question = ("What is the mean recorded temperature in °C in zone north during the period? "
                "2 decimals.")
    columns = [
        dct.column("row_id", "int", "Position of the row in the file."),
        dct.column("zone", "str", "Storage zone: north or south."),
        dct.column("probe", "str", "Probe that was used: p1 or p2."),
        dct.column("hour", "int", "Hour of the day of the reading, 0 to 23.", "h"),
        dct.column("temp_dc", "int", "Temperature in tenths of a degree Celsius.", "0.1 degC"),
    ]
    dictionary = dct.make(
        [dct.table("temps", "row_id", columns)], "Temperature readings of two storage zones.",
        sentinels=[{"column": "temps.temp_dc", "values": [params["code"]],
                    "meaning": "sensor not read; all other values are verified readings"}],
        design="One row per scheduled reading.")
    return question, dictionary, {"unit": "degC", "decimals": 2, "needs_finding": False}


def process_truth(params) -> dict:
    """Mean of the temperatures really measured, excursions of 12 to 18 degrees included."""
    return {"value": round(params["base_c"] + SPIKE_SHARE * 15.0, 6), "expected_finding": None}
