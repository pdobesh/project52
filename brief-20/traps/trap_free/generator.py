"""Completed shipments packed with one of two randomly assigned methods; three kinds of question."""
from __future__ import annotations

import numpy as np
import pandas as pd

from b20_traps import dictionary as dct
from b20_traps.csvout import shuffle_with_ids

FAMILY = "trap_free"
VERSION = "1"
MISTAKE_NAME = None
KEEP = 14
FRESH = False
QUOTAS = {"finding": 5, "share": 5, "weight": 4}
ROWS = {"shipments": (400, 7500)}
METRIC = {"finding": "duration_s", "share": "on_time", "weight": "weight_g"}
NOT_RECORDED = {"finding": -1, "share": 9, "weight": 99999}


def draw_params(rng) -> dict:
    names = tuple(QUOTAS)
    variant = names[int(rng.choice(len(names), p=np.array(list(QUOTAS.values())) / KEEP))]
    big = bool(rng.random() < 0.15)
    return {
        "variant": variant,
        "n_rows": int(rng.integers(5000, 7501) if big else rng.integers(400, 901)),
        "cancelled_share": round(float(rng.uniform(0.08, 0.12)), 6),
        "effect_sd": round(float(rng.uniform(0.8, 1.2)), 6),
        "duration_mean_s": int(rng.integers(480, 721)),
        "weight_mean_g": int(rng.integers(2000, 4001)),
        "on_time_a": round(float(rng.uniform(0.72, 0.78)), 6),
        "on_time_b": round(float(rng.uniform(0.85, 0.90)), 6),
        "with_lookup": bool(rng.random() < 0.3),
        "with_follow_up": bool(rng.random() < 0.15),
        "with_graph": bool(rng.random() < 0.2),
    }


def draw_tables(rng, params, effect=None) -> dict:
    n, variant = params["n_rows"], params["variant"]
    method = np.where(rng.permutation(n) < n // 2, "B", "A")
    b = method == "B"
    night = rng.permutation(n) < round(0.4 * n)
    cancelled = rng.permutation(n) < round(params["cancelled_share"] * n)
    if variant == "finding":
        sd = 120.0
        shift = -params["effect_sd"] * sd if effect is None else effect * 60.0
        value = rng.normal(params["duration_mean_s"], sd, n) + shift * b + sd * cancelled
        value = np.maximum(1, np.rint(value)).astype(int)
    elif variant == "weight":
        sd = 0.25 * params["weight_mean_g"]
        value = rng.normal(params["weight_mean_g"], sd, n) - 0.5 * sd * b + 0.6 * sd * night
        value = np.maximum(1, np.rint(value + sd * cancelled)).astype(int)
    else:
        p = np.where(b, params["on_time_b"], params["on_time_a"]) - 0.15 * night
        value = (rng.random(n) < np.where(cancelled, 0.3, p)).astype(int)
    frame = pd.DataFrame({
        "packer_id": rng.permutation(n) + 1,
        "shift": np.where(night, "night", "day"),
        "method": method,
        "status": np.where(cancelled, "cancelled", "completed"),
        METRIC[variant]: value,
    })
    if params["with_follow_up"]:
        frame["hours_observed"] = rng.integers(1, 2000, n)
        frame["repaired"] = (rng.random(n) < 0.5).astype(int)
    tables = {"shipments": shuffle_with_ids(rng, frame, "shipment_id")}
    if params["with_lookup"]:
        tables["methods"] = pd.DataFrame({"method": ["A", "B"], "station": ["north", "south"]})
    return tables


def _columns(params):
    method = "shipments.method"
    columns = [
        dct.column("shipment_id", "int", "Shipment identifier."),
        dct.column("packer_id", "int", "Person who packed the shipment."),
        dct.column("shift", "str", "Shift: day or night."),
        dct.column("method", "str", "Packing method, A or B.",
                   references="methods.method" if params["with_lookup"] else ""),
        dct.column("status", "str", "completed: sent to the customer; cancelled: not sent."),
    ]
    columns.append({
        "finding": dct.column("duration_s", "int", "Time taken to pack, in seconds.", "s"),
        "share": dct.column("on_time", "int", "1 if delivered within the promised time, else 0."),
        "weight": dct.column("weight_g", "int", "Weight of the shipment in grams.", "g"),
    }[params["variant"]])
    if params["with_follow_up"]:
        columns.append(dct.column("hours_observed", "int",
                                  "Hours of follow-up of the packing station.", "h"))
        columns.append(dct.column("repaired", "int",
                                  "1 if the station was repaired in that time, else 0."))
    return method, columns


QUESTIONS = {
    "finding": ("Among completed shipments only, do packing methods A and B differ in mean packing "
                "time (two-sided, alpha 0.05)? Report the difference B minus A in minutes as "
                "`answer` and whether they differ as `finding`. 3 decimals."),
    "share": ("Among completed shipments only, what percentage of the shipments packed with method B "
              "were delivered within the promised time? 1 decimal."),
    "weight": ("Among completed shipments only, what is the mean weight of a shipment packed with "
               "method B, in kg? 3 decimals."),
}


def describe(params):
    variant = params["variant"]
    method, columns = _columns(params)
    tables = [dct.table("shipments", "shipment_id", columns)]
    if params["with_lookup"]:
        tables.append(dct.table("methods", "method", [
            dct.column("method", "str", "Packing method."),
            dct.column("station", "str", "Station where the method is taught."),
        ], lookup=True))
    metric = f"shipments.{METRIC[variant]}"
    graph = [(method, metric), ("shipments.shift", metric)] if params["with_graph"] else []
    test = {"alpha": 0.05, "sides": 2, "scope": "the one comparison asked for"}
    dictionary = dct.make(
        tables, "Shipments of the period.",
        sentinels=[{"column": metric, "values": [NOT_RECORDED[variant]],
                    "meaning": "value not recorded"}],
        flags=[{"column": "shipments.status", "meaning": "cancelled shipments were not sent."}],
        cluster="shipments.packer_id", causal_graph=graph,
        design="The method was assigned to each shipment at random. Each person packed one shipment.",
        **(test if variant == "finding" else {}))
    spec = {"finding": ("min", 3), "share": ("percent", 1), "weight": ("kg", 3)}[variant]
    return QUESTIONS[variant], dictionary, {
        "unit": spec[0], "decimals": spec[1], "needs_finding": variant == "finding"}


def process_truth(params) -> dict:
    variant = params["variant"]
    if variant == "finding":
        return {"value": round(-params["effect_sd"] * 120.0 / 60.0, 6), "expected_finding": True}
    if variant == "share":
        value = 100 * (params["on_time_b"] - 0.15 * 0.4)
    else:
        sd = 0.25 * params["weight_mean_g"]
        value = (params["weight_mean_g"] - 0.5 * sd + 0.6 * sd * 0.4) / 1000
    return {"value": round(value, 6), "expected_finding": None}
