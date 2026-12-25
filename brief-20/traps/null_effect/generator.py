"""A new version of work instructions, assigned at random within three teams."""
from __future__ import annotations

import numpy as np
import pandas as pd

from b20_traps import dictionary as dct
from b20_traps.csvout import shuffle_with_ids

FAMILY = "null_effect"
VERSION = "1"
MISTAKE_NAME = None
KEEP = 14
FRESH = False
ROWS = {"tickets": (450, 900)}
TEAMS = ("t1", "t2", "t3")
TEAM_OFFSET_S = (0.0, 120.0, -90.0)
MEAN_S, SD_S = 1200.0, 240.0


def draw_params(rng) -> dict:
    return {
        "n_rows": int(rng.integers(450, 901)),
        "reopened_share_a": 0.06,
        "reopened_share_b": 0.14,
        "with_lookup": bool(rng.random() < 0.2),
        "with_graph": bool(rng.random() < 0.2),
    }


def draw_tables(rng, params, effect=None) -> dict:
    n = params["n_rows"]
    difference = 0.0 if effect is None else effect * 60.0
    team = rng.integers(0, 3, n)
    b = rng.random(n) < 0.5
    share = np.where(b, params["reopened_share_b"], params["reopened_share_a"])
    reopened = rng.random(n) < share
    seconds = (rng.normal(MEAN_S, SD_S, n) + np.array(TEAM_OFFSET_S)[team] + difference * b
               + SD_S * reopened)
    frame = pd.DataFrame({
        "team": np.array(TEAMS)[team],
        "version": np.where(b, "B", "A"),
        "status": np.where(reopened, "reopened", "closed"),
        "handle_s": np.maximum(1, np.rint(seconds)).astype(int),
    })
    tables = {"tickets": shuffle_with_ids(rng, frame, "ticket_id")}
    if params["with_lookup"]:
        tables["teams"] = pd.DataFrame({"team": list(TEAMS), "floor": [1, 2, 3]})
    return tables


def describe(params):
    question = ("Among closed tickets, does version B change mean handling time compared with A "
                "(two-sided, alpha 0.05)? Report the difference B minus A in minutes as `answer` "
                "and whether they differ as `finding`. 3 decimals.")
    columns = [
        dct.column("ticket_id", "int", "Ticket identifier."),
        dct.column("team", "str", "Team that handled the ticket: t1, t2 or t3.",
                   references="teams.team" if params["with_lookup"] else ""),
        dct.column("version", "str", "Version of the instructions, A or B."),
        dct.column("status", "str", "closed, or reopened for a ticket that came back."),
        dct.column("handle_s", "int", "Handling time in seconds.", "s"),
    ]
    tables = [dct.table("tickets", "ticket_id", columns)]
    if params["with_lookup"]:
        tables.append(dct.table("teams", "team", [
            dct.column("team", "str", "Team."),
            dct.column("floor", "int", "Floor where the team sits."),
        ], lookup=True))
    graph = [("tickets.version", "tickets.handle_s"), ("tickets.team", "tickets.handle_s")]
    dictionary = dct.make(
        tables, "Tickets of the period.",
        sentinels=[{"column": "tickets.handle_s", "values": [-1], "meaning": "time not recorded"}],
        flags=[{"column": "tickets.status", "meaning": "reopened tickets are not closed."}],
        causal_graph=graph if params["with_graph"] else [],
        design="The version was assigned at random to each ticket within its team.",
        alpha=0.05, sides=2, scope="the one comparison asked for")
    return question, dictionary, {"unit": "min", "decimals": 3, "needs_finding": True}


def process_truth(params) -> dict:
    return {"value": 0.0, "expected_finding": False}
