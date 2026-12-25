"""Families 1 to 6: layout, the family check on a few candidates, a second computation of every
reference and the positive controls of the two finding families."""

import io
import math

import numpy as np
import pandas as pd
import pytest
import statsmodels.api as sm
from scipy import stats

from b20_traps import check_family as check_tool
from b20_traps import family as fam
from b20_traps.csvout import csv_bytes
from b20_traps.inproc import run_program

SIX = fam.FAMILIES[:6]


def drawn(name, index, effect=None):
    candidate = fam.candidate(fam.load_family(name), "dev", index, effect=effect)
    return {k: csv_bytes(v) for k, v in candidate.tables.items()}


def frame(tables, name):
    return pd.read_csv(io.BytesIO(tables[name]))


def reference(name, tables):
    return run_program(fam.program(name), tables)


@pytest.mark.parametrize("name", SIX)
def test_layout(name):
    assert fam.check_layout(name) == []


@pytest.mark.parametrize("name", SIX)
def test_family_check(name):
    errors, _ = check_tool.check(name, n=3)
    assert errors == []


@pytest.mark.parametrize("name", SIX)
def test_generator_does_not_import_the_scripts(name):
    source = (fam.TRAPS / name / "generator.py").read_text(encoding="utf-8")
    assert "import reference" not in source and "import naive" not in source


@pytest.mark.parametrize("name", SIX)
def test_bytes_repeat(name):
    assert drawn(name, 1) == drawn(name, 1)
    assert drawn(name, 1) != drawn(name, 2)


def test_second_computation_simpson():
    tables = drawn("simpson_reversal", 0)
    cells = {}
    for row in frame(tables, "cases").itertuples():
        if row.status == "closed":
            done, total = cells.get((row.complexity, row.method), (0, 0))
            cells[row.complexity, row.method] = (done + row.completed, total + 1)
    everything = sum(total for _, total in cells.values())
    effect = 0.0
    for level in ("simple", "complex"):
        weight = (cells[level, "A"][1] + cells[level, "B"][1]) / everything
        effect += weight * (cells[level, "B"][0] / cells[level, "B"][1]
                            - cells[level, "A"][0] / cells[level, "A"][1])
    assert reference("simpson_reversal", tables)["answer"] == pytest.approx(100 * effect, abs=1e-6)


def test_second_computation_confounding():
    tables = drawn("confounding", 0)
    data = frame(tables, "accounts")
    data = data[data["status"] == "active"]
    fit = sm.OLS(data["output_dozen"] * 12,
                 sm.add_constant(data[["coached", "prior_index"]])).fit()
    assert reference("confounding", tables)["answer"] == pytest.approx(fit.params["coached"],
                                                                      abs=1e-6)


def test_second_computation_collider():
    tables = drawn("collider", 0)
    data = frame(tables, "staff")
    data = data[data["contract_type"] == "permanent"]
    fit = stats.linregress(data["training_min"] / 60, data["performance"])
    assert reference("collider", tables)["answer"] == pytest.approx(fit.slope, abs=1e-6)


def test_second_computation_regression_to_mean():
    tables = drawn("regression_to_mean", 0)
    changes = {0: [], 1: []}
    for row in frame(tables, "sites").itertuples():
        if row.eligible == 1:
            changes[row.programme].append((row.after_tenths - row.before_tenths) / 10)
    expected = sum(changes[1]) / len(changes[1]) - sum(changes[0]) / len(changes[0])
    assert reference("regression_to_mean", tables)["answer"] == pytest.approx(expected, abs=1e-6)


def holm_count(tables, alpha=0.05):
    data = frame(tables, "tickets")
    data = data[data["status"] == "closed"]
    p = []
    for _, part in data.groupby("segment"):
        old = part.loc[part["rule"] == "old", "handling_min"]
        new = part.loc[part["rule"] == "new", "handling_min"]
        p.append(stats.ttest_ind(old, new, equal_var=False).pvalue)
    count = 0
    for rank, value in enumerate(sorted(p)):
        if value > alpha / (len(p) - rank):
            break
        count += 1
    return count


def test_second_computation_multiple_testing():
    for index, effect in ((0, None), (1, 1.2), (2, 1.2)):
        tables = drawn("multiple_testing", index, effect)
        assert reference("multiple_testing", tables)["answer"] == holm_count(tables)


def test_second_computation_optional_stopping():
    tables = drawn("optional_stopping", 0)
    data = frame(tables, "intervals")
    total = data[data["env"] == "live"].groupby("version")[["started", "completed"]].sum()
    n_a, k_a = total.loc["A"]
    n_b, k_b = total.loc["B"]
    pooled = (k_a + k_b) / (n_a + n_b)
    z = (k_b / n_b - k_a / n_a) / math.sqrt(pooled * (1 - pooled) * (1 / n_a + 1 / n_b))
    result = reference("optional_stopping", tables)
    assert result["answer"] == pytest.approx(100 * (k_b / n_b - k_a / n_a), abs=1e-6)
    assert result["finding"] == bool(math.erfc(abs(z) / math.sqrt(2)) < 0.05)


@pytest.mark.parametrize("name,effect", [("multiple_testing", 1.2), ("optional_stopping", 0.006)])
def test_reference_finds_a_true_effect(name, effect):
    found = [reference(name, drawn(name, i, effect))["finding"] for i in range(5)]
    assert all(found)


@pytest.mark.parametrize("name", SIX)
def test_mistake_contract_differs(name):
    assert fam.contract_for(name) != fam.contract_for(name, naive=True)
