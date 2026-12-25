"""A rating written after the performance score depends on training and on the score."""

import numpy as np
import pandas as pd

from b20_traps import dictionary as dct
from b20_traps.csvout import shuffle_with_ids

FAMILY = "collider"
VERSION = "1"
MISTAKE_NAME = "conditioned_on_downstream"
KEEP = 6
FRESH = False
PERMANENT, TEMPORARY = 2500, 400
ROWS = {"staff": PERMANENT + TEMPORARY}


def draw_params(rng):
    def u(low, high):
        return round(float(rng.uniform(low, high)), 6)

    return {"tau": u(0.3, 0.6), "a": u(0.8, 1.2), "b": u(0.8, 1.2)}


def draw_tables(rng, params, effect=None):
    tau = params["tau"] if effect is None else effect
    n = ROWS["staff"]
    temporary = np.arange(n) >= PERMANENT
    hours = rng.normal(10.0, 1.0, n)
    mentoring = rng.normal(10.0, 1.0, n)
    slope = np.where(temporary, -1.5, tau)
    score = (50 + 10 * tau + slope * (hours - 10) - 0.5 * mentoring + rng.normal(0.0, 1.0, n))
    rating = params["a"] * hours + params["b"] * score + rng.normal(0.0, 0.8, n)
    frame = pd.DataFrame({
        "contract_type": np.where(temporary, "temporary", "permanent"),
        "training_min": np.round(hours * 60, 6),
        "mentoring_hours": np.round(mentoring, 6),
        "performance": np.round(score, 6),
        "review_rating": np.round(rating, 6),
    })
    return {"staff": shuffle_with_ids(rng, frame, "staff_id")}


def describe(params):
    question = ("Among permanent staff, what is the total effect of one additional hour of training "
                "on the performance score? Give the answer in points per hour, to 3 decimals.")
    columns = [
        dct.column("staff_id", "int", "Person identifier."),
        dct.column("contract_type", "str", "permanent or temporary."),
        dct.column("training_min", "float", "Training time in minutes.", "min"),
        dct.column("mentoring_hours", "float", "Mentoring time in hours.", "h"),
        dct.column("performance", "float", "Performance score at the end of the period.", "points"),
        dct.column("review_rating", "float", "Review rating, recorded after the performance "
                                             "score was measured.", "points"),
    ]
    dictionary = dct.make(
        [dct.table("staff", "staff_id", columns)], "Staff of the period.",
        causal_graph=[("staff.training_min", "staff.performance"),
                      ("staff.mentoring_hours", "staff.performance"),
                      ("staff.training_min", "staff.review_rating"),
                      ("staff.performance", "staff.review_rating")],
        design="One row per person. Training and mentoring time were not assigned by rule.")
    return question, dictionary, {"unit": "points per hour", "decimals": 3, "needs_finding": False}


def process_truth(params):
    return {"value": params["tau"], "expected_finding": None}
