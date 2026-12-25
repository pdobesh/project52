"""Energy per batch at two sites, recorded partly in kWh and partly in MJ."""
from __future__ import annotations

import numpy as np
import pandas as pd

from b20_traps import dictionary as dct
from b20_traps.csvout import shuffle_with_ids

FAMILY = "unit_mixup"
VERSION = "1"
MISTAKE_NAME = "units_not_converted"
KEEP = 6
FRESH = False
ROWS = {"batches": (400, 900)}
MJ_PER_KWH = 3.6


def draw_params(rng) -> dict:
    return {
        "n_batches": int(rng.integers(400, 901)),
        "median_kwh": round(float(rng.uniform(40.0, 80.0)), 6),
        "sigma": 0.3,
        "mj_share": round(float(rng.uniform(0.25, 0.40)), 6),
        "aborted_share": round(float(rng.uniform(0.08, 0.12)), 6),
    }


def draw_tables(rng, params, effect=None) -> dict:
    n = params["n_batches"]
    median = params["median_kwh"] if effect is None else effect
    energy = median * np.exp(rng.normal(0.0, params["sigma"], n))
    aborted = rng.permutation(n) < round(n * params["aborted_share"])
    energy = np.where(aborted, 0.5 * energy, energy)
    in_mj = rng.permutation(n) < round(n * params["mj_share"])
    frame = pd.DataFrame({
        "site": rng.choice(("s1", "s2"), n),
        "shift": rng.choice(("early", "late", "night"), n),
        "status": np.where(aborted, "aborted", "completed"),
        "energy": np.round(np.where(in_mj, energy * MJ_PER_KWH, energy), 6),
        "energy_unit": np.where(in_mj, "MJ", "kWh"),
    })
    return {"batches": shuffle_with_ids(rng, frame, "batch_id")}


def describe(params):
    question = "What is the mean energy per completed batch, in kWh? 2 decimals."
    columns = [
        dct.column("batch_id", "int", "Batch identifier."),
        dct.column("site", "str", "Site: s1 or s2."),
        dct.column("shift", "str", "Shift: early, late or night."),
        dct.column("status", "str", "completed: the batch ran to its end; aborted: stopped early."),
        dct.column("energy", "float", "Energy used, in the unit given by energy_unit."),
        dct.column("energy_unit", "str", "kWh or MJ; 1 kWh = 3.6 MJ."),
    ]
    dictionary = dct.make(
        [dct.table("batches", "batch_id", columns)], "Batches started during the period.",
        flags=[{"column": "batches.status", "meaning": "aborted batches were stopped early."}],
        conversions=[{"column": "batches.energy", "unit_column": "batches.energy_unit",
                      "units": {"kWh": 1, "MJ": 0.277778}}],
        design="One row per batch.")
    return question, dictionary, {"unit": "kWh", "decimals": 2, "needs_finding": False}


def process_truth(params) -> dict:
    mean = params["median_kwh"] * float(np.exp(params["sigma"] ** 2 / 2))
    return {"value": round(mean, 6), "expected_finding": None}
