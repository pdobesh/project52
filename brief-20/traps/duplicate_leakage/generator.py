"""Specimens read three times each; a nearest-neighbour rule assigns one of two grades."""
from __future__ import annotations

import numpy as np
import pandas as pd

from b20_traps import dictionary as dct
from b20_traps.csvout import shuffle_with_ids

FAMILY = "duplicate_leakage"
VERSION = "1"
MISTAKE_NAME = "row_level_split"
KEEP = 6
FRESH = False
SPECIMENS = 240
READINGS = 3
STANDARDS = 240
ROWS = {"readings": SPECIMENS * READINGS + STANDARDS}
NOISE = 0.12
AXES = ("z1", "z2", "z3", "z4")


def draw_params(rng) -> dict:
    return {"distance": round(float(rng.uniform(1.4, 1.7)), 6)}


def _specimens(rng, n, distance):
    grade = rng.permutation(np.arange(n) % 2)
    centre = rng.normal(0.0, 1.0, (n, 4)) + np.where(grade == 0, -1.0, 1.0)[:, None] * distance / 4
    return grade, centre


def draw_tables(rng, params, effect=None) -> dict:
    distance = params["distance"] if effect is None else effect
    grade, centre = _specimens(rng, SPECIMENS, distance)
    who = np.repeat(np.arange(SPECIMENS), READINGS)
    z = centre[who] + rng.normal(0.0, NOISE, (len(who), 4))
    # Reference standards of the instrument: fixed points, not specimens.
    kind = np.array(["specimen"] * len(who) + ["standard"] * STANDARDS)
    standard_grade = rng.permutation(np.arange(STANDARDS) % 2)
    standard_z = rng.normal(0.0, NOISE, (STANDARDS, 4)) + np.where(
        standard_grade == 0, -4.0, 4.0)[:, None]
    codes = rng.permutation(SPECIMENS + STANDARDS) + 1
    frame = pd.DataFrame(np.round(np.vstack([z, standard_z]), 6), columns=list(AXES))
    frame.insert(0, "specimen_id", np.concatenate(
        [codes[:SPECIMENS][who], codes[SPECIMENS:]]))
    frame.insert(1, "kind", kind)
    frame.insert(2, "bench", rng.choice(("b1", "b2", "b3"), len(frame)))
    frame["grade"] = np.where(np.concatenate([grade[who], standard_grade]) == 0, "A", "B")
    return {"readings": shuffle_with_ids(rng, frame, "row_id")}


def describe(params):
    question = (
        "A 1-nearest-neighbour rule (Euclidean distance on z1 to z4) assigns grade A or B. Estimate "
        "the share of specimen readings it would grade correctly for specimens that are not in this "
        "table. Use all specimen readings, and no standards. Answer as a share between 0 and 1, "
        "3 decimals."
    )
    columns = [
        dct.column("row_id", "int", "Position of the row in the file."),
        dct.column("specimen_id", "int",
                   "Physical item that was read; one item can have several rows."),
        dct.column("kind", "str", "specimen: a sample to be graded; standard: an instrument check."),
        dct.column("bench", "str", "Bench where the reading was taken: b1, b2 or b3."),
    ]
    columns += [dct.column(a, "float", "Standardised measurement.") for a in AXES]
    columns.append(dct.column("grade", "str", "Grade assigned by the laboratory: A or B."))
    dictionary = dct.make(
        [dct.table("readings", "row_id", columns)],
        "Readings of specimens and of instrument standards.",
        flags=[{"column": "readings.kind", "meaning": "standard rows are instrument checks."}],
        cluster="readings.specimen_id",
        design="Each specimen was read several times on the same instrument.")
    return question, dictionary, {"unit": "1", "decimals": 3, "needs_finding": False}


def process_truth(params) -> dict:
    """Accuracy on new specimens against 240 known ones, averaged over a fixed simulation."""
    rng = np.random.default_rng(7)
    shares = []
    for _ in range(40):
        grade, centre = _specimens(rng, SPECIMENS, params["distance"])
        known = np.repeat(np.arange(SPECIMENS), READINGS)
        train = centre[known] + rng.normal(0.0, NOISE, (len(known), 4))
        new_grade, new_centre = _specimens(rng, 1000, params["distance"])
        test = new_centre + rng.normal(0.0, NOISE, (1000, 4))
        d = (test**2).sum(1)[:, None] + (train**2).sum(1)[None, :] - 2 * test @ train.T
        shares.append((grade[known][d.argmin(1)] == new_grade).mean())
    return {"value": round(float(np.mean(shares)), 6), "expected_finding": None}
