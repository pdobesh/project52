"""Acceptance point 1: no statistic without a task key, no interval over pooled trials."""

import pytest

import evalstats as es


def row(task, trial, correct, arm="A", source="sim"):
    return {"arm": arm, "task_id": task, "trial_no": trial, "is_correct": correct, "source": source}


def trials(arm="A", n=3):
    return [row(f"t{i}", t, i % 3 > 0, arm) for i in range(9) for t in range(1, n + 1)]


def test_task_outcomes_groups_by_task_and_orders_trials():
    rows = [row("t1", 2, False), row("t1", 1, True), row("t2", 1, True, arm="B")]
    assert es.task_outcomes(rows) == {"A": {"t1": [True, False]}, "B": {"t2": [True]}}


@pytest.mark.parametrize("broken", [{"task_id": None}, {"task_id": ""}, {}])
def test_row_without_a_task_key(broken):
    bad = {k: v for k, v in row("t1", 1, True).items() if k != "task_id"} | broken
    rows = trials() + [bad]
    for call in (
        lambda: es.task_outcomes(rows),
        lambda: es.rate_interval(rows, "A"),
        lambda: es.paired_differences(rows, "A", "B"),
        lambda: es.discordant_counts(rows, "A", "B"),
    ):
        with pytest.raises(es.MissingTaskKey):
            call()


def test_interval_over_pooled_trials_is_refused():
    for method in ("wilson", "cp"):
        with pytest.raises(es.PooledTrialsError):
            es.rate_interval(trials(), "A", method)


def test_intervals_over_tasks_are_given():
    means = [float(i % 3 > 0) for i in range(9)]
    assert es.rate_interval(trials(), "A") == es.t_interval(means)
    passes = [3 * (i % 3 > 0) for i in range(9)]
    assert es.rate_interval(trials(), "A", "beta_binomial") == es.beta_binomial_interval(passes, 3)
    assert es.rate_interval(trials(n=1), "A", "cp") == es.cp_interval(6, 9)


@pytest.mark.parametrize("function", [es.t_interval, es.paired_t, es.sign_flip_p, es.noninferiority_bound])
def test_numeric_functions_refuse_trial_rows(function):
    with pytest.raises(TypeError):
        function(trials())
    assert function([0.0, 1.0, 1.0]) is not None


def test_pairs_need_one_trial_for_mcnemar():
    a, b = trials("A", 1), [dict(r, arm="B", is_correct=True) for r in trials("A", 1)]
    assert es.discordant_counts(a + b, "A", "B") == (3, 0)
    assert es.paired_differences(a + b, "A", "B") == [1.0, 0.0, 0.0] * 3
    with pytest.raises(es.PooledTrialsError):
        es.discordant_counts(trials("A") + trials("B"), "A", "B")
    with pytest.raises(ValueError, match="same tasks"):
        es.paired_differences(a + b[1:], "A", "B")


def test_sources_and_duplicates():
    with pytest.raises(ValueError, match="sources"):
        es.task_outcomes([row("t1", 1, True), row("t2", 1, True, source="real")])
    with pytest.raises(ValueError, match="twice"):
        es.task_outcomes([row("t1", 1, True), row("t1", 1, True)])
    with pytest.raises(ValueError, match="is_correct"):
        es.task_outcomes([row("t1", 1, None)])
