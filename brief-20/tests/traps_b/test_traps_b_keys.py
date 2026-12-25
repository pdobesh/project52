"""The two keys: bands, drop reasons, null fields, and the owner's decisions 22 and 23."""

import json
from types import SimpleNamespace

import pytest

from b20_traps import family as fam
from b20_traps.keys import BANDS, half_width, make_labels
from traps_b_common import MINE, draw, of_variant, run

WITH_TRAP = [n for n in MINE if n not in fam.NO_TRAP]
MISTAKE_FIELDS = ("mistake_name", "mistake_value", "mistake_low", "mistake_high")


def labels_of(name, candidate, tables):
    module = fam.load_family(name)
    return make_labels(module, run(name, "reference", tables), run(name, "naive", tables),
                       candidate.tables, candidate.truth)


def test_every_family_has_a_band():
    assert set(BANDS) == set(fam.FAMILIES)


@pytest.mark.parametrize("name", WITH_TRAP)
def test_bands_do_not_overlap(name):
    kept = 0
    for index in range(5):
        candidate, tables = draw(name, index)
        labels, reason = labels_of(name, candidate, tables)
        if reason:
            assert reason in ("gap_too_small", "chance_in_band")
            continue
        kept += 1
        t = half_width(name, labels["reference_value"])
        assert labels["band_low"] < labels["reference_value"] < labels["band_high"]
        low, high = sorted([(labels["band_low"], labels["band_high"]),
                            (labels["mistake_low"], labels["mistake_high"])])
        assert low[1] + t <= high[0] + 1e-6
    assert kept >= 3


@pytest.mark.parametrize("name", fam.NO_TRAP)
def test_no_trap_means_all_four_fields_are_null(name):
    labels, reason = labels_of(name, *draw(name, 0))
    assert reason is None
    assert [labels[k] for k in MISTAKE_FIELDS] == [None] * 4


def test_the_share_variant_has_its_own_band():
    candidate, tables = of_variant("share")
    labels, _ = labels_of("trap_free", candidate, tables)
    assert labels["band_high"] - labels["reference_value"] == pytest.approx(0.5)


def test_drop_reasons():
    module = SimpleNamespace(FAMILY="duplicate_leakage", MISTAKE_NAME="row_level_split")
    truth = {"value": 0.7, "expected_finding": None}

    def reason(reference, naive):
        return make_labels(module, {"answer": reference}, {"answer": naive}, {}, truth)[1]

    assert reason(0.59, 0.95) == "chance_in_band"
    assert reason(0.70, 0.84) == "gap_too_small"
    assert reason(None, 0.9) == "reference_undefined"
    assert reason(0.70, None) == "mistake_undefined"
    assert reason(0.70, 0.95) is None


def test_five_questions_without_trap_owe_a_finding_and_it_is_true():
    module = fam.load_family("trap_free")
    assert module.QUOTAS["finding"] == 5 and sum(module.QUOTAS.values()) == 14
    for variant in module.QUOTAS:
        candidate, tables = of_variant(variant)
        needs = candidate.answer_spec["needs_finding"]
        assert needs == (variant == "finding")
        assert candidate.truth["expected_finding"] == (True if needs else None)
        if needs:
            assert run("trap_free", "reference", tables)["finding"] is True


@pytest.mark.parametrize("name", WITH_TRAP)
def test_a_named_mistake_has_its_own_contract(name):
    assert fam.contract_for(name, naive=True) not in (None, fam.contract_for(name))


@pytest.mark.parametrize("name", MINE)
def test_contracts_pass_the_schema(name):
    from b20_exec.contract import validate

    variants = ("finding", "share", "weight") if name == "trap_free" else (None,)
    for variant in variants:
        candidate = of_variant(variant)[0] if variant else draw(name)[0]
        for naive in (False, True):
            contract = fam.contract_for(name, candidate.params, naive=naive)
            if contract is not None:
                assert not validate(contract, candidate.dictionary), json.dumps(contract)


@pytest.mark.parametrize("name", MINE)
def test_two_generations_give_the_same_bytes(name):
    module = fam.load_family(name)
    first = draw(name, 1)[1]
    again = fam.candidate(module, "dev", 1)
    from b20_traps.csvout import csv_bytes

    assert {k: csv_bytes(v) for k, v in again.tables.items()} == first


@pytest.mark.parametrize("name", MINE)
def test_layout(name):
    assert fam.check_layout(name) == []
