"""Two machine settings, each on a few machines that make many parts."""
from __future__ import annotations

import math

import numpy as np
import pandas as pd

from b20_traps import dictionary as dct
from b20_traps.csvout import shuffle_with_ids

FAMILY = "pseudo_replication"
VERSION = "1"
MISTAKE_NAME = "parts_as_independent"
KEEP = 6
FRESH = True
ROWS = {"parts": (400, 1300)}
SETUP_SHARE = 0.20
BASE_NM = 120.0


def draw_params(rng) -> dict:
    return {
        "machines": int(rng.integers(6, 9)),
        "parts_per_machine": int(rng.integers(40, 61)),
        "between_share": round(float(rng.uniform(0.4, 0.6)), 6),
        "total_sd": round(float(rng.uniform(2.0, 5.0)), 6),
    }


def draw_tables(rng, params, effect=None) -> dict:
    difference = 0.0 if effect is None else effect
    m, n = 2 * params["machines"], params["parts_per_machine"]
    between = params["total_sd"] * math.sqrt(params["between_share"])
    within = params["total_sd"] * math.sqrt(1 - params["between_share"])
    counts = rng.integers(round(0.8 * n), round(1.2 * n) + 1, m)
    setting = rng.permutation(np.arange(m) % 2)
    level = BASE_NM + rng.normal(0.0, between, m) + difference * setting
    who = np.repeat(np.arange(m), counts)
    total = len(who)
    setup = rng.random(total) < SETUP_SHARE
    offset = rng.normal(0.0, 4.0 * params["total_sd"], m)  # each machine is off in its own way
    torque = level[who] + rng.normal(0.0, within, total) + np.where(setup, offset[who], 0.0)
    codes = rng.permutation(m) + 1
    frame = pd.DataFrame({
        "machine_id": codes[who],
        "setting": np.where(setting[who] == 0, "A", "B"),
        "gauge": rng.choice(("g1", "g2"), total),
        "status": np.where(setup, "setup", "run"),
        "torque_cnm": np.rint(torque * 100).astype(int),
    })
    return {"parts": shuffle_with_ids(rng, frame, "part_id")}


def describe(params):
    question = ("Do settings A and B differ in mean torque across machines of this type (two-sided, "
                "alpha 0.05), for parts made in normal running? Report as `answer` the half-width of "
                "the 95% confidence interval of the difference in means, in N·m, and as `finding` "
                "whether they differ. 3 decimals.")
    columns = [
        dct.column("part_id", "int", "Part identifier."),
        dct.column("machine_id", "int", "Machine that made the part."),
        dct.column("setting", "str", "Setting of the machine: A or B."),
        dct.column("gauge", "str", "Gauge that measured the part: g1 or g2."),
        dct.column("status", "str", "run: normal running; setup: made while the machine was set up."),
        dct.column("torque_cnm", "int", "Torque of the part in newton centimetres.", "cN·m"),
    ]
    dictionary = dct.make(
        [dct.table("parts", "part_id", columns)], "Parts made on machines of one type.",
        flags=[{"column": "parts.status", "meaning": "setup parts are not normal running."}],
        cluster="parts.machine_id",
        design="A setting is assigned to a whole machine; parts of one machine share its adjustment.",
        alpha=0.05, sides=2, scope="the one comparison asked for")
    return question, dictionary, {"unit": "N·m", "decimals": 3, "needs_finding": True}


def process_truth(params) -> dict:
    """The half-width of an interval has no value in the process; no difference is."""
    return {"value": None, "expected_finding": False}
