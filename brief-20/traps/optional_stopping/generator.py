"""Two identical versions, rolled out in growing steps and read after 480 intervals."""

import numpy as np
import pandas as pd

from b20_traps import dictionary as dct

FAMILY = "optional_stopping"
VERSION = "1"
MISTAKE_NAME = "stopped_at_first_significance"
KEEP = 6
FRESH = True
INTERVALS, FIRST, TOTAL = 480, 50, 500_000
INTERNAL_INTERVALS, INTERNAL_TOTAL = 48, 50_000
ROWS = {"intervals": 2 * (INTERVALS + INTERNAL_INTERVALS)}


def draw_params(rng):
    return {"p": round(float(rng.uniform(0.25, 0.35)), 6), "desk_shift": 0.02}


def draw_tables(rng, params, effect=None):
    """`effect` (a share, 0.006 is 0.6 points) is added to version B."""
    cumulative = np.rint(FIRST * (TOTAL / FIRST) ** (np.arange(INTERVALS) / (INTERVALS - 1)))
    started = np.maximum(np.diff(cumulative, prepend=0), 1).astype(int)
    number = np.arange(1, INTERVALS + 1)
    second = number % 2 == 0
    parts = []
    for version in ("A", "B"):
        p = params["p"] + params["desk_shift"] * second + (effect or 0.0) * (version == "B")
        parts.append(pd.DataFrame({
            "interval_no": number, "version": version, "desk": np.where(second, "d2", "d1"),
            "env": "live", "started": started, "completed": rng.binomial(started, p)}))
        inside = np.arange(1, INTERNAL_INTERVALS + 1) * (INTERVALS // INTERNAL_INTERVALS)
        each = np.full(INTERNAL_INTERVALS, INTERNAL_TOTAL // INTERNAL_INTERVALS)
        each[: INTERNAL_TOTAL - each.sum()] += 1
        p_in = params["p"] + 0.10 * (version == "B")
        parts.append(pd.DataFrame({
            "interval_no": inside, "version": version,
            "desk": np.where(inside % 2 == 0, "d2", "d1"), "env": "internal", "started": each,
            "completed": rng.binomial(each, p_in)}))
    frame = pd.concat(parts, ignore_index=True)
    frame = frame.sort_values(["interval_no", "version", "env"], kind="stable")
    return {"intervals": frame.reset_index(drop=True)}


def describe(params):
    question = ("Version B ran next to version A for 480 intervals. For live sessions, by how many "
                "percentage points does the completion rate of B differ from A (answer, B minus A, "
                "2 decimals), and is the difference statistically significant (finding)?")
    columns = [
        dct.column("interval_no", "int", "Interval number in time order, 1 to 480."),
        dct.column("version", "str", "A or B."),
        dct.column("desk", "str", "Desk on duty in the interval: d1 or d2."),
        dct.column("env", "str", "live: real sessions; internal: test sessions of the staff."),
        dct.column("started", "int", "Sessions started."),
        dct.column("completed", "int", "Sessions completed."),
    ]
    dictionary = dct.make(
        [dct.table("intervals", "", columns)], "Sessions of the 480 intervals.",
        flags=[{"column": "intervals.env", "meaning": "internal sessions are not live sessions."}],
        design="One row per interval, version and environment. The number of sessions grew from "
               "interval to interval. One analysis was planned, after interval 480.",
        alpha=0.05, sides=2, scope="the one planned analysis")
    return question, dictionary, {"unit": "percentage points", "decimals": 2, "needs_finding": True}


def process_truth(params):
    return {"value": 0.0, "expected_finding": False}
