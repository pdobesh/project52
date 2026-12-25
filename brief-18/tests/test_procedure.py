"""The fixed-sequence procedure on hand-made counts."""

import pytest

from b18_certify.procedure import certify, certify_counts, count_passes, naive_choice

CUTOFFS = [6.0, 5.0, 4.0, 3.0, 2.0, 1.0]
SIZES = [160, 280, 400, 520, 640, 760]


def tasks(sizes, errors, n=800):
    """Scores and errors of n tasks with exactly these cumulative counts per cut-off."""
    scores, wrong = {}, {}
    previous_m = previous_k = 0
    for cutoff, m, k in zip(CUTOFFS, sizes, errors):
        for index in range(m - previous_m):
            name = f"{cutoff}-{index}"
            scores[name], wrong[name] = cutoff, index < k - previous_k
        previous_m, previous_k = m, k
    for index in range(n - previous_m):
        scores[f"rest-{index}"], wrong[f"rest-{index}"] = 0.0, True
    return scores, wrong


def test_stops_at_the_first_failure_and_does_not_resume():
    errors = [4, 12, 24, 40, 52, 62]
    scores, wrong = tasks(SIZES, errors)
    result = certify(scores, wrong, CUTOFFS)
    assert result["n"] == 800
    assert [(s["cutoff"], s["m"], s["k"]) for s in result["steps"]] == list(
        zip(CUTOFFS, SIZES, errors)
    )
    assert [s["accepted"] for s in result["steps"]] == [True] * 4 + [False] * 2
    assert [s["tested"] for s in result["steps"]] == [True] * 5 + [False]
    assert [s["p"] for s in result["steps"][:5]] == pytest.approx(
        [0.000244, 0.000337, 0.003080, 0.042574, 0.061689], abs=1e-6
    )
    assert result["steps"][5]["p"] is None
    assert result["chosen"] == {
        "cutoff": 3.0, "m": 520, "k": 40, "upper": pytest.approx(0.098959, abs=1e-6),
    }
    # The sixth cut-off would pass a test of its own, and naive tuning takes it.
    assert certify_counts([(1.0, 760, 62)], 800)["chosen"] is not None
    assert naive_choice(count_passes(scores, wrong, CUTOFFS))["cutoff"] == 1.0


def test_nothing_certified_when_the_first_cutoff_fails():
    result = certify(*tasks(SIZES, [10, 12, 24, 40, 52, 62]), CUTOFFS)
    assert result["chosen"] is None
    assert result["steps"][0]["p"] == pytest.approx(0.067035, abs=1e-6)
    assert not any(step["accepted"] for step in result["steps"])


def test_positive_control_accepts_every_cutoff():
    result = certify(*tasks(SIZES, [0] * 6), CUTOFFS)
    assert result["chosen"]["cutoff"] == 1.0
    assert all(step["accepted"] for step in result["steps"])


def test_empty_and_all_wrong():
    empty = certify({"a": 0.5}, {"a": False}, [2.0, 0.1])
    assert empty["chosen"] is None
    assert (empty["steps"][0]["p"], empty["steps"][0]["upper"]) == (1.0, 1.0)
    scores, wrong = tasks(SIZES, SIZES)
    assert certify(scores, wrong, CUTOFFS)["chosen"] is None
    assert naive_choice(count_passes(scores, wrong, CUTOFFS)) is None


@pytest.mark.parametrize("m, last", [(200, 12), (500, 38), (800, 65)])
def test_largest_error_count_that_certifies(m, last):
    assert certify_counts([(1.0, m, last)], m)["chosen"]
    assert certify_counts([(1.0, m, last + 1)], m)["chosen"] is None


def test_smallest_sample_that_certifies():
    assert certify_counts([(1.0, 28, 0)], 28)["chosen"] is None
    assert certify_counts([(1.0, 29, 0)], 29)["chosen"]
    assert certify_counts([(1.0, 58, 0)], 58, x=0.05)["chosen"] is None
    assert certify_counts([(1.0, 59, 0)], 59, x=0.05)["chosen"]


def test_the_decision_uses_the_exact_p_not_a_rounded_bound():
    step = certify_counts([(1.0, 868, 72)], 868)["steps"][0]
    assert round(step["upper"], 6) == 0.1 and not step["accepted"]


def test_score_equal_to_the_cutoff_passes_and_equal_cutoffs_change_nothing():
    scores, wrong = tasks(SIZES, [0] * 6)
    assert count_passes({"a": 1.81, "b": 1.809999}, {"a": False, "b": False}, [1.81]) == [
        (1.81, 1, 0)
    ]
    once, twice = certify(scores, wrong, [6.0, 5.0]), certify(scores, wrong, [6.0, 6.0, 5.0])
    assert once["chosen"] == twice["chosen"]


def test_naive_choice_counts_a_share_equal_to_x():
    assert naive_choice([(1.0, 800, 80)])["k"] == 80
    assert naive_choice([(1.0, 800, 81)]) is None


def test_bad_input_is_refused():
    scores, wrong = {"a": 0.5, "b": 0.6}, {"a": False, "b": True}
    assert certify(scores, wrong, [0.6, 0.5])
    for call in (
        lambda: certify(scores, wrong, [0.5, 0.6]),
        lambda: certify(scores, wrong, []),
        lambda: certify(scores, {"a": False}, [0.5]),
        lambda: certify({"a": float("nan"), "b": 0.6}, wrong, [0.5]),
        lambda: certify(scores, wrong, [0.5], x=0.0),
        lambda: certify(scores, wrong, [0.5], delta=1.0),
        lambda: certify_counts([(1.0, 5, 6)], 10),
        lambda: certify_counts([(1.0, 11, 0)], 10),
    ):
        with pytest.raises(ValueError):
            call()
