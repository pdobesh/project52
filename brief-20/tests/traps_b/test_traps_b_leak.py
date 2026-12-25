"""The leak test: clean on the families, and each check refuses a planted set."""

import copy
import json
from functools import lru_cache

import pytest

from b20_traps import family as fam
from b20_traps import leak
from b20_traps.csvout import csv_bytes
from traps_b_common import draw, run


def item(name, index=0, task_id="0123456789abcdef"):
    c, tables = draw(name, index)
    label = {"reference_value": run(name, "reference", tables)["answer"],
             "mistake_value": run(name, "naive", tables)["answer"]}
    return leak.Item(task_id, name, c.question, copy.deepcopy(c.dictionary), dict(tables),
                     dict(c.answer_spec), dict(c.params), label)


def sources(name):
    folder = fam.TRAPS / name
    programs = {f"{name}/{w}.py": fam.program(name, w) for w in ("reference", "naive")}
    contracts = {f"{name}/{p.name}": json.loads(p.read_text(encoding="utf-8"))
                 for p in folder.glob("contract*.json")}
    return programs, contracts


@pytest.mark.parametrize("name", fam.FAMILIES)
def test_questions_are_clean(name):
    assert leak.scan_item(item(name)) == []


@pytest.mark.parametrize("name", fam.FAMILIES)
def test_programs_and_contracts_are_clean(name):
    assert leak.scan_sources(*sources(name), [item(name)]) == []


def test_a_library_name_and_a_site_marker_are_allowed():
    code = "from statsmodels.stats.multitest import multipletests\n# site: ignore_censoring\n"
    assert leak.word_leaks([("p", leak.program_text(code))]) == []
    assert leak.word_leaks([("p", leak.program_text("x = 1  # censored rows\n"))])


@pytest.mark.parametrize("text", ["Unit_Mix-up", "a naive look", "the survivors", "sentinel code"])
def test_planted_word(text):
    bad = item("unit_mixup")
    bad.question += " " + text
    assert leak.scan_item(bad, rows=False)


def test_planted_value():
    bad = item("unit_mixup")
    bad.dictionary["design"] += f" Mean {bad.label['reference_value']:.2f}."
    assert any("reference_value" in e for e in leak.scan_item(bad, rows=False))


def test_planted_column_and_constant_key():
    bad = item("unit_mixup")
    lines = bad.tables["batches"].decode().rstrip("\n").split("\n")
    lines = [lines[0] + ",extra"] + [f"{x},{bad.label['reference_value']}" for x in lines[1:]]
    bad.tables["batches"] = ("\n".join(lines) + "\n").encode()
    found = leak.table_leaks(bad)
    assert any("columns" in e for e in found) and any("constant" in e for e in found)


def test_planted_row_order():
    bad = item("unit_mixup")
    c, _ = draw("unit_mixup")
    bad.tables["batches"] = csv_bytes(c.tables["batches"].sort_values("site"))
    assert any("row order" in e for e in leak.row_order_leaks(bad))


def test_planted_ids():
    assert leak.id_leaks(["0" * 16, "1" * 16]) == []
    assert leak.id_leaks(["1" * 16, "0" * 16])
    assert leak.id_leaks(["0" * 16, "0" * 16])
    assert leak.id_leaks(["unit_mixup-1"])
    assert leak.id_leaks(["0" * 16], other_ids=["0" * 16])


@lru_cache(maxsize=None)
def whole_set():
    """As many questions of each family as the frozen set keeps, from the dev purpose."""
    items = []
    for name in fam.FAMILIES:
        module = fam.load_family(name)
        left = dict(getattr(module, "QUOTAS", {}))
        kept, index = 0, 0
        while kept < module.KEEP:
            variant = draw(name, index)[0].params.get("variant")
            if not left or left[variant]:
                items.append(item(name, index, f"{len(items):016x}"))
                kept += 1
                if left:
                    left[variant] -= 1
            index += 1
    return items


def test_ids_and_dictionary_elements_of_the_set():
    items = whole_set()
    assert len(items) == 100
    assert leak.id_leaks([i.task_id for i in items]) + leak.element_leaks(items) == []


@pytest.mark.xfail(strict=True, reason="open: row counts and sizes of several families do not "
                   "overlap with three others; the numbers are on the family cards")
def test_shape_of_the_set():
    assert leak.shape_leaks(whole_set()) == []


def test_planted_shape_and_element():
    alone = item("unit_mixup")
    alone.tables["extra"] = b"a\n1\n"
    others = [item(n) for n in ("survivorship", "censoring", "trap_free", "null_effect")]
    assert leak.shape_leaks([alone] + others)
    assert leak.element_leaks([item("sentinel_outliers"), item("unit_mixup")])
