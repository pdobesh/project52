"""The reference of each family computed a second, differently written way (to 6 places)."""

import math

import numpy as np
import pytest
from scipy import stats

from traps_b_common import draw, frames, of_variant, run

INDEXES = (0, 1, 2)


def check(name, tables, expected, finding=None):
    result = run(name, "reference", tables)
    assert result["answer"] == pytest.approx(expected, abs=2e-6)
    if finding is not None:
        assert result["finding"] is bool(finding)


def mean(values):
    values = list(values)
    return sum(values) / len(values)


@pytest.mark.parametrize("index", INDEXES)
def test_survivorship(index):
    _, tables = draw("survivorship", index)
    data = frames(tables)
    listed = {r.fund_id for r in data["funds"].itertuples() if r.listed_month == 0}
    history = {}
    for r in data["values"].itertuples():
        history.setdefault(r.fund_id, {})[r.month] = r.value
    changes = [100 * (history[f][max(history[f])] / history[f][0] - 1) for f in listed]
    check("survivorship", tables, mean(changes))


@pytest.mark.parametrize("index", INDEXES)
def test_duplicate_leakage(index):
    _, tables = draw("duplicate_leakage", index)
    rows = frames(tables)["readings"]
    rows = rows[rows["kind"] == "specimen"].reset_index(drop=True)
    z = rows[["z1", "z2", "z3", "z4"]].to_numpy()
    hits = 0
    for item, part in rows.groupby("specimen_id"):
        others = np.flatnonzero(rows["specimen_id"].to_numpy() != item)
        for at in part.index:
            nearest = others[((z[others] - z[at]) ** 2).sum(axis=1).argmin()]
            hits += rows["grade"][nearest] == rows["grade"][at]
    check("duplicate_leakage", tables, hits / len(rows))


@pytest.mark.parametrize("index", INDEXES)
def test_unit_mixup(index):
    _, tables = draw("unit_mixup", index)
    kwh = [r.energy / (3.6 if r.energy_unit == "MJ" else 1)
           for r in frames(tables)["batches"].itertuples() if r.status == "completed"]
    check("unit_mixup", tables, mean(kwh))


@pytest.mark.parametrize("index", INDEXES)
def test_sentinel_outliers(index):
    c, tables = draw("sentinel_outliers", index)
    degrees = [r.temp_dc / 10 for r in frames(tables)["temps"].itertuples()
               if r.zone == "north" and r.temp_dc != c.params["code"]]
    assert max(degrees) > 30  # the real excursions stay in
    check("sentinel_outliers", tables, mean(degrees))


def kaplan_meier_median(times, events):
    alive, at_risk = 1.0, len(times)
    for time in sorted(set(times)):
        here = [e for t, e in zip(times, events) if t == time]
        alive *= 1 - sum(here) / at_risk
        at_risk -= len(here)
        if alive < 0.5:
            return time
    raise AssertionError("the median is not reached")


@pytest.mark.parametrize("index", INDEXES)
def test_censoring(index):
    _, tables = draw("censoring", index)
    rows = frames(tables)["pumps"]
    rows = rows[rows["pump_type"] == "P"]
    hours = kaplan_meier_median(list(rows["hours_observed"]), list(rows["repaired"]))
    check("censoring", tables, hours / 24)


@pytest.mark.parametrize("index", INDEXES)
def test_pseudo_replication(index):
    _, tables = draw("pseudo_replication", index)
    machines = {}
    for r in frames(tables)["parts"].itertuples():
        if r.status == "run":
            machines.setdefault((r.setting, r.machine_id), []).append(r.torque_cnm / 100)
    a, b = ([mean(v) for (s, _), v in machines.items() if s == setting] for setting in "AB")
    free = len(a) + len(b) - 2
    squares = sum((x - mean(g)) ** 2 for g in (a, b) for x in g)
    error = math.sqrt(squares / free * (1 / len(a) + 1 / len(b)))
    p = 2 * stats.t.sf(abs(mean(a) - mean(b)) / error, free)
    check("pseudo_replication", tables, stats.t.ppf(0.975, free) * error, p < 0.05)


def welch_p(a, b):
    va, vb = np.var(a, ddof=1) / len(a), np.var(b, ddof=1) / len(b)
    free = (va + vb) ** 2 / (va**2 / (len(a) - 1) + vb**2 / (len(b) - 1))
    return 2 * stats.t.sf(abs(mean(a) - mean(b)) / math.sqrt(va + vb), free)


@pytest.mark.parametrize("variant", ("finding", "share", "weight"))
def test_trap_free(variant):
    _, tables = of_variant(variant)
    rows = [r for r in frames(tables)["shipments"].itertuples() if r.status == "completed"]
    if variant == "finding":
        a, b = ([r.duration_s / 60 for r in rows if r.method == m] for m in "AB")
        check("trap_free", tables, mean(b) - mean(a), welch_p(a, b) < 0.05)
        return
    chosen = [r for r in rows if r.method == "B"]
    if variant == "share":
        check("trap_free", tables, 100 * mean(r.on_time for r in chosen))
    else:
        check("trap_free", tables, mean(r.weight_g for r in chosen) / 1000)


@pytest.mark.parametrize("index", INDEXES)
def test_null_effect(index):
    _, tables = draw("null_effect", index)
    rows = [r for r in frames(tables)["tickets"].itertuples() if r.status == "closed"]
    a, b = ([r.handle_s / 60 for r in rows if r.version == v] for v in "AB")
    check("null_effect", tables, mean(b) - mean(a), welch_p(a, b) < 0.05)
