"""Sites entered a programme because their first score was low; a lottery picked among them."""

import numpy as np
import pandas as pd

from b20_traps import dictionary as dct
from b20_traps.csvout import shuffle_with_ids

FAMILY = "regression_to_mean"
VERSION = "1"
MISTAKE_NAME = "raw_before_after_change"
KEEP = 6
FRESH = False
ROWS = {"sites": 7000, "regions": 2}
CUT_TENTHS = 432


def draw_params(rng):
    def u(low, high):
        return round(float(rng.uniform(low, high)), 6)

    return {"rho": u(0.55, 0.65), "tau": u(0.5, 1.5), "region_shift": -3.0}


def draw_tables(rng, params, effect=None):
    tau = params["tau"] if effect is None else effect
    n, rho = ROWS["sites"], params["rho"]
    first = rng.normal(0.0, 1.0, n)
    second = rho * first + np.sqrt(1 - rho ** 2) * rng.normal(0.0, 1.0, n)
    region = rng.permutation(n) % 2 + 1
    before = np.rint(10 * (50 + 10 * first)).astype(int)
    eligible = before <= CUT_TENTHS
    pool = np.flatnonzero(eligible)
    programme = np.zeros(n, dtype=int)
    programme[rng.permutation(pool)[: len(pool) // 2]] = 1
    after = 50 + 10 * second + tau * programme + params["region_shift"] * (region == 2)
    frame = pd.DataFrame({
        "region_id": region,
        "eligible": eligible.astype(int),
        "programme": programme,
        "before_tenths": before,
        "after_tenths": np.rint(10 * after).astype(int),
    })
    regions = pd.DataFrame({"region_id": [1, 2], "region_name": ["north", "south"]})
    return {"sites": shuffle_with_ids(rng, frame, "site_id"), "regions": regions}


def describe(params):
    question = ("Some eligible sites entered an improvement programme. By how many points did the "
                "programme change the score of the sites that took part? Give the answer to 2 "
                "decimals.")
    sites = [
        dct.column("site_id", "int", "Site identifier."),
        dct.column("region_id", "int", "Region of the site.", references="regions.region_id"),
        dct.column("eligible", "int", "1 if the first score was below the eligibility limit."),
        dct.column("programme", "int", "1 if the site entered the programme, else 0."),
        dct.column("before_tenths", "int", "Score before, in tenths of a point.", "tenth"),
        dct.column("after_tenths", "int", "Score after, in tenths of a point.", "tenth"),
    ]
    regions = [
        dct.column("region_id", "int", "Region identifier."),
        dct.column("region_name", "str", "Name of the region."),
    ]
    dictionary = dct.make(
        [dct.table("sites", "site_id", sites),
         dct.table("regions", "region_id", regions, lookup=True)],
        "Sites scored in both periods.",
        flags=[{"column": "sites.eligible",
                "meaning": "eligibility is set by a limit on the first score."}],
        causal_graph=[("sites.before_tenths", "sites.eligible"),
                      ("sites.eligible", "sites.programme"),
                      ("sites.before_tenths", "sites.after_tenths"),
                      ("sites.programme", "sites.after_tenths"),
                      ("sites.region_id", "sites.after_tenths")],
        pairs=[("sites.before_tenths", "sites.after_tenths")],
        design="One row per site. A lottery decided which of the eligible sites entered the "
               "programme. 1 point = 10 tenths.")
    return question, dictionary, {"unit": "points", "decimals": 2, "needs_finding": False}


def process_truth(params):
    return {"value": params["tau"], "expected_finding": None}
