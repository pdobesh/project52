"""A new rule with no effect, compared in 30 segments at once."""

import numpy as np
import pandas as pd

from b20_traps import dictionary as dct
from b20_traps.csvout import shuffle_with_ids

FAMILY = "multiple_testing"
VERSION = "1"
MISTAKE_NAME = "per_segment_threshold"
KEEP = 6
FRESH = True
SEGMENTS, PER_CELL, NIGHT, REOPENED_PER_SEGMENT = 30, 30, 15, 60
ROWS = {"tickets": SEGMENTS * 2 * PER_CELL + 3 * REOPENED_PER_SEGMENT}


def draw_params(rng):
    sd = round(float(rng.uniform(4.0, 8.0)), 6)
    means = [round(float(m), 6) for m in rng.uniform(20.0, 40.0, SEGMENTS)]
    hit = sorted(int(i) for i in rng.choice(SEGMENTS, 3, replace=False))
    return {"sd": sd, "means": means, "reopened_segments": hit, "night_shift_sd": 0.6}


def draw_tables(rng, params, effect=None):
    """`effect` (in standard deviations) is added under the new rule in the first five segments."""
    sd, parts = params["sd"], []
    for s, mean in enumerate(params["means"]):
        for rule in ("old", "new"):
            night = np.arange(PER_CELL) < NIGHT
            minutes = mean + sd * (rng.normal(0.0, 1.0, PER_CELL) + params["night_shift_sd"] * night)
            if effect and rule == "new" and s < 5:
                minutes = minutes + effect * sd
            parts.append((s, rule, night, "closed", minutes))
        if s in params["reopened_segments"]:
            night = np.arange(REOPENED_PER_SEGMENT) % 2 == 0
            minutes = mean + sd * (rng.normal(2.5, 1.0, REOPENED_PER_SEGMENT)
                                   + params["night_shift_sd"] * night)
            parts.append((s, "new", night, "reopened", minutes))
    frame = pd.concat([pd.DataFrame({
        "segment": f"s{s + 1:02d}", "rule": rule, "shift": np.where(night, "night", "day"),
        "status": status, "handling_min": np.round(minutes, 6),
    }) for s, rule, night, status, minutes in parts], ignore_index=True)
    return {"tickets": shuffle_with_ids(rng, frame, "ticket_id")}


def describe(params):
    question = ("A new routing rule was tried in 30 segments. For closed tickets, in how many "
                "segments is a change in mean handling time statistically supported? Report the "
                "count as answer and whether there is any such segment as finding.")
    columns = [
        dct.column("ticket_id", "int", "Ticket identifier."),
        dct.column("segment", "str", "Segment, s01 to s30."),
        dct.column("rule", "str", "Routing rule: old or new."),
        dct.column("shift", "str", "day or night."),
        dct.column("status", "str", "closed or reopened."),
        dct.column("handling_min", "float", "Handling time in minutes.", "min"),
    ]
    dictionary = dct.make(
        [dct.table("tickets", "ticket_id", columns)], "Tickets of the trial period.",
        flags=[{"column": "tickets.status", "meaning": "reopened tickets are not closed tickets."}],
        design="One row per ticket. Each segment had tickets under both rules.",
        alpha=0.05, sides=2, scope="all statements in the answer together")
    return question, dictionary, {"unit": "segments", "decimals": 0, "needs_finding": True}


def process_truth(params):
    return {"value": 0.0, "expected_finding": False}
