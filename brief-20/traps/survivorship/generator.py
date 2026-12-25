"""Funds listed at the start of a window; a fund stops publishing once it falls below a floor."""
from __future__ import annotations

import numpy as np
import pandas as pd

from b20_traps import dictionary as dct

FAMILY = "survivorship"
VERSION = "1"
MISTAKE_NAME = "survivors_only"
ROWS = {"funds": (300, 300), "values": (5000, 7500)}
KEEP = 6
FRESH = False
MONTHS = 24
LATE_FUNDS = 45
DRIFT = 0.002
PAIRS = ((0.04, 0.85), (0.05, 0.80))  # (monthly volatility, floor as a multiple of the start)
CATEGORIES = ("equity", "bond", "mixed")
REGIONS = ("north", "south")


def draw_params(rng) -> dict:
    vol, floor = PAIRS[int(rng.integers(len(PAIRS)))]
    return {"vol": vol, "floor": floor, "start_value": int(rng.integers(8, 13)) * 10}


def _paths(rng, n, vol, floor, drift, months):
    """Relative values by month and the last published month of each fund."""
    rel = np.exp(np.cumsum(rng.normal(drift, vol, (n, months)), axis=1))
    below = rel < floor
    last = np.where(below.any(axis=1), below.argmax(axis=1) + 1, months)
    return rel, last


def draw_tables(rng, params, effect=None) -> dict:
    drift = DRIFT if effect is None else effect
    n_first = ROWS["funds"][0] - LATE_FUNDS
    listed = np.concatenate([np.zeros(n_first, int), rng.integers(1, 13, LATE_FUNDS)])
    n = len(listed)
    rel = np.ones((n, MONTHS + 1))
    last = np.zeros(n, int)
    for start in np.unique(listed):
        idx = np.flatnonzero(listed == start)
        extra = 0.0 if start == 0 else 0.012  # later launches ran in a stronger market
        r, stop = _paths(rng, len(idx), params["vol"], params["floor"], drift + extra,
                         MONTHS - start)
        rel[idx, start + 1:] = r
        last[idx] = start + stop
    order = rng.permutation(n)
    listed, rel, last = listed[order], rel[order], last[order]
    ids = np.arange(1, n + 1)
    funds = pd.DataFrame({
        "fund_id": ids,
        "region": rng.choice(REGIONS, n),
        "category": rng.choice(CATEGORIES, n),
        "listed_month": listed,
        "last_month": last,
    })
    month = np.arange(MONTHS + 1)[None, :]
    published = (month >= listed[:, None]) & (month <= last[:, None])
    who, when = np.nonzero(published)
    values = pd.DataFrame({
        "fund_id": ids[who],
        "month": when,
        "value": np.round(params["start_value"] * rel[who, when], 6),
    })
    values = values.sort_values(["month", "fund_id"], kind="stable").reset_index(drop=True)
    return {"funds": funds, "values": values}


def describe(params):
    question = (
        "For all funds listed at month 0, what is the simple mean percentage change in value over "
        "the 24-month window, each fund counted once? A fund's change runs from month 0 to its "
        "last published value. Answer in percent, 2 decimals."
    )
    funds = [
        dct.column("fund_id", "int", "Fund identifier."),
        dct.column("region", "str", "Sales region: north or south."),
        dct.column("category", "str", "Asset category: equity, bond or mixed."),
        dct.column("listed_month", "int", "Month in which the fund was first listed.", "month"),
        dct.column("last_month", "int", "Last month with a published value.", "month"),
    ]
    values = [
        dct.column("fund_id", "int", "Fund identifier.", references="funds.fund_id"),
        dct.column("month", "int", "Month of the window, 0 to 24.", "month"),
        dct.column("value", "float", "Published value of one share.", "EUR"),
    ]
    dictionary = dct.make(
        [dct.table("funds", "fund_id", funds), dct.table("values", ["fund_id", "month"], values)],
        "Funds listed during a 24-month window.",
        design="The table values has one row per fund and month up to the last published month.")
    return question, dictionary, {"unit": "percent", "decimals": 2, "needs_finding": False}


def process_truth(params) -> dict:
    """Mean change of all funds listed at month 0, from a large fixed simulation."""
    rng = np.random.default_rng(7)
    rel, last = _paths(rng, 200_000, params["vol"], params["floor"], DRIFT, MONTHS)
    final = rel[np.arange(len(last)), last - 1]
    return {"value": round(float(100 * (final.mean() - 1)), 6), "expected_finding": None}
