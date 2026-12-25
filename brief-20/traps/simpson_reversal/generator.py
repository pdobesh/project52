"""Two handling methods, chosen more often for one kind of case than for the other."""

import numpy as np
import pandas as pd

from b20_traps import dictionary as dct
from b20_traps.csvout import shuffle_with_ids

FAMILY = "simpson_reversal"
VERSION = "1"
MISTAKE_NAME = "crude_rate_difference"
KEEP = 6
FRESH = False
CLOSED, VOID = 6000, 600
ROWS = {"cases": CLOSED + VOID}


def draw_params(rng):
    def u(low, high):
        return round(float(rng.uniform(low, high)), 6)

    return {"q": u(0.18, 0.22), "base_simple": u(0.82, 0.88), "base_complex": u(0.50, 0.56),
            "d": u(0.04, 0.07), "desk_shift": -0.20}


def draw_tables(rng, params, effect=None):
    d = params["d"] if effect is None else effect
    simple = np.arange(ROWS["cases"]) % 2 == 0
    void = np.arange(ROWS["cases"]) >= CLOSED
    share_b = np.where(void, 0.9, np.where(simple, params["q"], 1 - params["q"]))
    b = rng.random(len(simple)) < share_b
    second = rng.random(len(simple)) < 0.5
    p = np.where(simple, params["base_simple"], params["base_complex"])
    p = p + d * b + params["desk_shift"] * second
    p = np.where(void, 0.2, p)
    frame = pd.DataFrame({
        "method": np.where(b, "B", "A"),
        "complexity": np.where(simple, "simple", "complex"),
        "desk": np.where(second, "d2", "d1"),
        "status": np.where(void, "void", "closed"),
        "completed": (rng.random(len(simple)) < p).astype(int),
    })
    return {"cases": shuffle_with_ids(rng, frame, "case_id")}


def describe(params):
    question = ("Closed support cases were handled with method A or method B. What is the effect of "
                "using method B instead of method A on the completion rate of closed cases, in "
                "percentage points? Give the answer to 2 decimals.")
    columns = [
        dct.column("case_id", "int", "Case identifier."),
        dct.column("method", "str", "Handling method, A or B."),
        dct.column("complexity", "str", "simple or complex, set before the method is chosen."),
        dct.column("desk", "str", "Desk that handled the case: d1 or d2."),
        dct.column("status", "str", "closed, or void for a record that is not a closed case."),
        dct.column("completed", "int", "1 if the case was completed, else 0."),
    ]
    dictionary = dct.make(
        [dct.table("cases", "case_id", columns)], "Support cases of the period.",
        flags=[{"column": "cases.status", "meaning": "void records are not closed cases."}],
        causal_graph=[("cases.complexity", "cases.method"), ("cases.complexity", "cases.completed"),
                      ("cases.method", "cases.completed"), ("cases.desk", "cases.completed")],
        design="One row per case. The method was chosen by the person handling the case.")
    return question, dictionary, {"unit": "percentage points", "decimals": 2, "needs_finding": False}


def process_truth(params):
    return {"value": round(100 * params["d"], 6), "expected_finding": None}
