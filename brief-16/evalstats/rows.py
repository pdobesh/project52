"""Entry point for trial rows (eval-result-v1): reduce to one value per task before any statistic."""

import numpy as np

from .rates import beta_binomial_interval, cp_interval, t_interval


class MissingTaskKey(ValueError):
    """A trial row has no task_id, so its task is unknown."""


class PooledTrialsError(ValueError):
    """The call would treat several trials of one task as independent observations."""


def task_outcomes(rows):
    """{arm: {task_id: [is_correct, ...]}}, trials ordered by trial_no."""
    found, sources = {}, set()
    for number, row in enumerate(rows, start=1):
        if not row.get("task_id"):
            raise MissingTaskKey(f"row {number} has no task_id")
        if not isinstance(row.get("is_correct"), (bool, np.bool_)):
            raise ValueError(f"row {number}: is_correct must be true or false")
        sources.add(row.get("source"))
        trials = found.setdefault(row["arm"], {}).setdefault(row["task_id"], {})
        trial = row.get("trial_no", len(trials) + 1)
        if trial in trials:
            raise ValueError(f"row {number}: trial {trial} of this task and arm appears twice")
        trials[trial] = bool(row["is_correct"])
    if len(sources) > 1:
        raise ValueError("rows of different sources are never pooled")
    return {
        arm: {task: [trials[t] for t in sorted(trials)] for task, trials in tasks.items()}
        for arm, tasks in found.items()
    }


def _arm(outcomes, arm):
    if arm not in outcomes:
        raise ValueError(f"no rows for arm {arm!r}")
    return outcomes[arm]


def rate_interval(rows, arm, method="t", conf=0.95):
    """Interval for the pass rate of one arm over tasks.

    "t" and "beta_binomial" use one value per task. "cp" needs exactly one trial per task. A Wilson
    interval over the pooled trials is refused.
    """
    trials = list(_arm(task_outcomes(rows), arm).values())
    if method == "t":
        return t_interval([np.mean(t) for t in trials], conf)
    if method == "beta_binomial":
        return beta_binomial_interval([sum(t) for t in trials], [len(t) for t in trials], conf)
    if method == "cp":
        if any(len(t) > 1 for t in trials):
            raise PooledTrialsError("Clopper-Pearson needs one trial per task; use t or beta_binomial")
        return cp_interval(sum(t[0] for t in trials), len(trials), conf)
    if method == "wilson":
        raise PooledTrialsError("an interval over pooled trials is refused; the unit is the task")
    raise ValueError(f"unknown method {method!r}")


def _pairs(rows, arm_a, arm_b):
    outcomes = task_outcomes(rows)
    a, b = _arm(outcomes, arm_a), _arm(outcomes, arm_b)
    if a.keys() != b.keys():
        raise ValueError("both arms need the same tasks")
    return [(a[task], b[task]) for task in sorted(a)]


def paired_differences(rows, arm_a, arm_b):
    """Pass rate of B minus pass rate of A per task, ordered by task_id."""
    return [float(np.mean(b) - np.mean(a)) for a, b in _pairs(rows, arm_a, arm_b)]


def discordant_counts(rows, arm_a, arm_b):
    """(b, c) for McNemar: tasks where only B, and where only A, is correct."""
    pairs = _pairs(rows, arm_a, arm_b)
    if any(len(a) > 1 or len(b) > 1 for a, b in pairs):
        raise PooledTrialsError("McNemar needs one trial per task and arm")
    return sum(b[0] and not a[0] for a, b in pairs), sum(a[0] and not b[0] for a, b in pairs)
