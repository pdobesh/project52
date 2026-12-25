"""The screen takes candidates in order and counts every try."""

import pytest

from b20_grade.screen import FAMILIES, merge_rows, quotas, screen_family
from b20_traps.family import load_family
from grade_fake_source import Source, runner


def test_places():
    frozen = quotas("frozen")
    assert sum(sum(q.values()) for q in frozen.values()) == 100
    assert frozen["trap_free"] == load_family("trap_free").QUOTAS
    assert sum(sum(q.values()) for q in quotas("dev").values()) == 28


@pytest.mark.parametrize("family", FAMILIES)
def test_every_family_fills(family):
    kept, row = screen_family(Source(), family, "frozen", runner)
    assert row["passed"] and row["kept"] == len(kept) == row["wanted"]
    assert row["reference_correct"] == row["tried"]


def test_trap_free_strata():
    kept, row = screen_family(Source(), "trap_free", "frozen", runner)
    needs = [k.candidate.answer_spec["needs_finding"] for k in kept]
    assert needs.count(True) == 5 and needs.count(False) == 9
    variants = [k.candidate.params["variant"] for k in kept]
    assert [variants.count(v) for v in ("finding", "share", "weight")] == [5, 5, 4]
    assert row["tried"] == 14  # a candidate of a full variant is not a try


def test_drops_are_counted_with_their_reason():
    source = Source({("confounding", 0): "gap", ("confounding", 2): "undefined"})
    _, row = screen_family(source, "confounding", "frozen", runner)
    assert row["dropped_by_reason"] == {"gap_too_small": 1, "reference_undefined": 1}
    assert row["kept_indices"] == [1, 3, 4, 5, 6, 7] and row["tried"] == 8


def test_rate_family_counts_the_fresh_sets():
    source = Source({("optional_stopping", 0): "noisy_reference",
                     ("optional_stopping", 1): "quiet_naive"})
    _, row = screen_family(source, "optional_stopping", "frozen", runner)
    assert row["dropped_by_reason"] == {"fresh_naive_rate": 1, "fresh_reference_rate": 1}
    assert row["fresh_sets"] == 8 * 20 and row["reference_k"] == 4 and row["naive_k"] == 7 * 20


def test_cap_and_second_attempt():
    source = Source({("confounding", i): "gap" for i in range(100)})
    _, first = screen_family(source, "confounding", "frozen", runner, cap=60)
    assert first["tried"] == 60 and not first["passed"]
    _, second = screen_family(source, "confounding", "frozen", runner, start=100)
    assert second["passed"] and second["kept_indices"][0] == 100


def test_low_share_fails_although_the_places_filled():
    source = Source({("confounding", i): "gap" for i in range(30)})
    _, row = screen_family(source, "confounding", "frozen", runner)
    assert row["kept"] == 6 and not row["passed"]


def test_an_attempt_is_never_overwritten():
    row = {"family": "collider", "attempt": 1}
    with pytest.raises(SystemExit):
        merge_rows([row], [row])
