"""Score and cut-off rule. No test here has a label, because the module takes none."""

import json
import random

import pytest

from b18_certify.score import (
    LLM_CUTOFFS,
    NO_SCORE,
    llm_scores,
    model_scores,
    pick_cutoffs,
    score_task,
)


def row(task_id="t1", arm="model", pred="crash_loop", p_max=0.81, trial_no=1, **extra):
    return {
        "taskset_sha256": "0" * 64, "task_id": task_id, "split": "calibration", "arm": arm,
        "model_id": arm, "artefact_sha256": "1" * 64 if arm == "model" else None,
        "config_hash": None, "trial_no": trial_no, "pred": pred, "p": None, "p_max": p_max,
        "run_id": "r", **extra,
    }


def test_score_of_one_task():
    assert score_task(row(), "crash_loop") == 1.81
    assert score_task(row(), "queue_lag") == 0.81
    assert score_task(row(), "abstain") == 0.81
    assert score_task(row(p_max=1), "crash_loop") == 2.0


def test_six_decimals_and_json_round_trip():
    assert score_task(row(p_max=0.8123456), "crash_loop") == 1.812346
    assert score_task(row(p_max=0.1234565), "queue_lag") == 0.123456  # half to even
    for millionths in range(166_667, 1_000_001, 997):
        score = score_task(row(p_max=millionths / 1e6), "crash_loop")
        assert score == float(f"{1 + millionths / 1e6:.6f}") == json.loads(json.dumps(score))


@pytest.mark.parametrize("p_max", [None, float("nan"), -0.1, 1.1, True, "0.9"])
def test_no_usable_score_passes_no_cutoff(p_max):
    assert score_task(row(p_max=p_max), "crash_loop") == NO_SCORE
    assert not NO_SCORE >= 0.0


def test_abstain_and_missing_rules_have_no_score():
    assert score_task(row(pred="abstain"), "abstain") == NO_SCORE
    assert score_task(row(), None) == NO_SCORE


def test_model_scores_use_only_model_and_rules():
    rows = [
        row("a"), row("a", "rules", "crash_loop", None), row("a", "majority", "queue_lag", None),
        row("b", p_max=0.4), row("b", "rules", "abstain", None),
    ]
    assert model_scores(rows) == {"a": 1.81, "b": 0.4}
    assert model_scores(reversed(rows)) == {"a": 1.81, "b": 0.4}


def test_model_scores_refuse_bad_input():
    good = [row("a"), row("a", "rules", p_max=None)]
    assert model_scores(good)
    bad = [
        good[:1],
        good + [row("a")],
        [row("a", trial_no=2), good[1]],
        [row("a", label_observed="crash_loop"), good[1]],
        [row("a", ambiguous=False), good[1]],
        good + [row("b", artefact_sha256="2" * 64), row("b", "rules", p_max=None)],
    ]
    for rows in bad:
        with pytest.raises(ValueError):
            model_scores(rows)


def samples(task_id, *preds):
    return [row(task_id, "llm", pred, None, number) for number, pred in enumerate(preds, 1)]


def test_llm_scores():
    rows = (
        samples("a", "crash_loop", "crash_loop", "crash_loop", "crash_loop")
        + samples("b", "crash_loop", "crash_loop", "queue_lag", "crash_loop")
        + samples("c", "crash_loop", "queue_lag", "queue_lag", "queue_lag")
        + samples("d", "abstain", "abstain", "abstain", "abstain")
    )
    assert llm_scores(rows) == {"a": 3, "b": 2, "c": 0, "d": 0}
    assert LLM_CUTOFFS == (3, 2, 1, 0)
    with pytest.raises(ValueError):
        llm_scores(rows[:-1])


def test_cutoffs_let_the_planned_share_pass():
    scores = {f"t{i}": i / 1000 for i in range(1, 201)}
    cutoffs = pick_cutoffs(scores)
    assert cutoffs == [0.161, 0.131, 0.101, 0.071, 0.041, 0.011]
    passed = [sum(score >= cutoff for score in scores.values()) for cutoff in cutoffs]
    assert passed == [40, 70, 100, 130, 160, 190]
    assert passed[0] * 800 / 200 >= 29  # the first cut-off can certify something
    strict = [sum(score > cutoff for score in scores.values()) for cutoff in cutoffs]
    assert strict == [39, 69, 99, 129, 159, 189]


def test_cutoffs_do_not_depend_on_the_order_of_the_lines():
    values = [i / 1000 for i in range(1, 201)]
    shuffled = random.Random(18).sample(values, len(values))
    assert pick_cutoffs(shuffled) == pick_cutoffs(values)
    changed = [0.1605 if value == 0.161 else value for value in values]
    assert pick_cutoffs(changed) != pick_cutoffs(values)


def test_ties_all_pass_and_may_merge_cutoffs():
    tied = [1.9] * 60 + [i / 1000 for i in range(1, 141)]
    cutoffs = pick_cutoffs(tied)
    assert [sum(s >= c for s in tied) for c in cutoffs[:2]] == [60, 70]
    merged = pick_cutoffs([1.9] * 80 + [i / 1000 for i in range(1, 121)])
    assert merged[0] == merged[1] > merged[2] and len(merged) == 6


def test_cutoffs_refuse_bad_input():
    with pytest.raises(ValueError):
        pick_cutoffs([])
    with pytest.raises(ValueError):
        pick_cutoffs([0.5, float("nan")])
    with pytest.raises(ValueError):
        pick_cutoffs([0.5] * 200, targets=(0.5, 0.2))
    with pytest.raises(ValueError):
        pick_cutoffs([0.5] * 180 + [NO_SCORE] * 20)
    assert pick_cutoffs([0.5] * 190 + [NO_SCORE] * 10) == [0.5] * 6
