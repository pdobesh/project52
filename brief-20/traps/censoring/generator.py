"""Time from installation to first repair of pumps, watched for different lengths of time."""
from __future__ import annotations

import numpy as np
import pandas as pd

from b20_traps import dictionary as dct
from b20_traps.csvout import shuffle_with_ids

FAMILY = "censoring"
VERSION = "1"
MISTAKE_NAME = "follow_up_end_as_event"
KEEP = 6
FRESH = False
PUMPS, OTHER_TYPE = 500, 150
ROWS = {"pumps": PUMPS + OTHER_TYPE}
# (Weibull shape, scale in days, shortest follow-up, longest follow-up)
TRIPLES = ((1.2, 300, 60, 600), (1.5, 500, 100, 900), (1.2, 400, 60, 800))
DUTIES = {"light": 1.5, "normal": 1.0, "heavy": 0.65}
DUTY_SHARES = (0.25, 0.5, 0.25)


def draw_params(rng) -> dict:
    shape, scale, low, high = TRIPLES[int(rng.integers(len(TRIPLES)))]
    return {"shape": shape, "scale": int(scale), "low": int(low), "high": int(high)}


def draw_tables(rng, params, effect=None) -> dict:
    scale = params["scale"] if effect is None else effect
    n = ROWS["pumps"]
    wanted = rng.permutation(n) < PUMPS
    duty = rng.choice(tuple(DUTIES), n, p=DUTY_SHARES)
    factor = np.array([DUTIES[d] for d in duty]) * np.where(wanted, 1.0, 0.3)
    life = scale * factor * rng.weibull(params["shape"], n)
    watched = rng.uniform(params["low"], params["high"], n)
    hours = np.maximum(1, np.rint(np.minimum(life, watched) * 24)).astype(int)
    frame = pd.DataFrame({
        "pump_type": np.where(wanted, "P", "Q"),
        "line": rng.choice(("l1", "l2"), n),
        "duty": duty,
        "hours_observed": hours,
        "repaired": (life <= watched).astype(int),
    })
    return {"pumps": shuffle_with_ids(rng, frame, "pump_id")}


def describe(params):
    question = ("What is the median time from installation to first repair, in days, for pumps of "
                "type P? Do not assume a distribution. 0 decimals.")
    columns = [
        dct.column("pump_id", "int", "Pump identifier."),
        dct.column("pump_type", "str", "Pump type: P or Q."),
        dct.column("line", "str", "Line where the pump is installed: l1 or l2."),
        dct.column("duty", "str", "Duty class of the position: light, normal or heavy."),
        dct.column("hours_observed", "int",
                   "Hours from installation to the first repair or to the end of follow-up, "
                   "whichever came first.", "h"),
        dct.column("repaired", "int",
                   "1 if the row ends with a repair; 0 if the pump was still running when "
                   "follow-up ended."),
    ]
    dictionary = dct.make(
        [dct.table("pumps", "pump_id", columns)], "Pumps installed during the programme.",
        flags=[{"column": "pumps.repaired", "meaning": "0: still running at the end of follow-up."}],
        design="One row per pump. Pumps were installed at different dates and followed until one "
               "common date.")
    return question, dictionary, {"unit": "days", "decimals": 0, "needs_finding": False}


def process_truth(params) -> dict:
    """Median of the mixture of the three duty classes, by bisection."""
    shares = np.array(DUTY_SHARES)
    scales = params["scale"] * np.array(list(DUTIES.values()))
    low, high = 0.0, 10.0 * params["scale"]
    for _ in range(60):
        mid = (low + high) / 2
        alive = float((shares * np.exp(-((mid / scales) ** params["shape"]))).sum())
        low, high = (mid, high) if alive > 0.5 else (low, mid)
    return {"value": round(low, 6), "expected_finding": None}
