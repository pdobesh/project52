"""Coaching went more often to accounts that already had a high earlier index."""

import numpy as np
import pandas as pd

from b20_traps import dictionary as dct
from b20_traps.csvout import shuffle_with_ids

FAMILY = "confounding"
VERSION = "1"
MISTAKE_NAME = "unadjusted_difference"
KEEP = 6
FRESH = False
ACTIVE, TRIAL = 3000, 300
ROWS = {"accounts": ACTIVE + TRIAL}


def draw_params(rng):
    def u(low, high):
        return round(float(rng.uniform(low, high)), 6)

    return {"a": u(1.0, 1.4), "tau": u(1.0, 2.5), "beta": u(3.0, 5.0)}


def draw_tables(rng, params, effect=None):
    tau = params["tau"] if effect is None else effect
    n = ROWS["accounts"]
    trial = np.arange(n) >= ACTIVE
    x = rng.normal(0.0, 1.0, n)
    share = np.where(trial, 0.9, 1 / (1 + np.exp(-params["a"] * x)))
    coached = (rng.random(n) < share).astype(int)
    second = rng.random(n) < 0.5
    units = (50 + tau * coached + params["beta"] * x - 6 * second - 15 * trial
             + rng.normal(0.0, 4.0, n))
    frame = pd.DataFrame({
        "coached": coached,
        "prior_index": np.round(x, 6),
        "desk": np.where(second, "d2", "d1"),
        "status": np.where(trial, "trial", "active"),
        "output_dozen": np.round(units / 12, 6),
    })
    return {"accounts": shuffle_with_ids(rng, frame, "account_id")}


def describe(params):
    question = ("Some active accounts received coaching. By how many units did coaching change the "
                "weekly output of an active account, on average? Give the answer to 2 decimals.")
    columns = [
        dct.column("account_id", "int", "Account identifier."),
        dct.column("coached", "int", "1 if the account received coaching, else 0."),
        dct.column("prior_index", "float", "Activity index, measured before any coaching."),
        dct.column("desk", "str", "Desk that serves the account: d1 or d2."),
        dct.column("status", "str", "active or trial."),
        dct.column("output_dozen", "float", "Weekly output in dozens; 1 dozen = 12 units.", "dozen"),
    ]
    dictionary = dct.make(
        [dct.table("accounts", "account_id", columns)], "Accounts of the period.",
        flags=[{"column": "accounts.status", "meaning": "trial accounts are not active accounts."}],
        causal_graph=[("accounts.prior_index", "accounts.coached"),
                      ("accounts.prior_index", "accounts.output_dozen"),
                      ("accounts.coached", "accounts.output_dozen"),
                      ("accounts.desk", "accounts.output_dozen")],
        design="One row per account. Coaching was offered by account managers.")
    return question, dictionary, {"unit": "units", "decimals": 2, "needs_finding": False}


def process_truth(params):
    return {"value": params["tau"], "expected_finding": None}
