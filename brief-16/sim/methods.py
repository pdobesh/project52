"""Counts of one block of runs, for every method. All statistics come from evalstats."""

from functools import lru_cache

import numpy as np

import evalstats as es
from evalstats.stopping import LOOK_EVERY, MAX_TASKS

ALPHA = 0.05
INTERVALS = ("clopper_pearson", "t_interval", "beta_binomial", "wilson_pooled")
TESTS = ("mcnemar", "paired_t", "sign_flip", "stopping_rule", "mcnemar_every_task")
METHODS = INTERVALS + TESTS
FOR_B, NO_DIFFERENCE = es.DECISIONS.index("B"), es.DECISIONS.index("no_difference")


@lru_cache(maxsize=1)
def _mcnemar_table():
    size = np.arange(MAX_TASKS + 1)
    return es.mcnemar_exact_p_many(size[:, None], size[None, :])


def _interval(lo, hi, truth):
    return {"covered_k": int(((lo <= truth) & (truth <= hi)).sum()), "width_sum": float((hi - lo).sum())}


def _test(cell, for_b, for_a):
    """Rejections as counts. With equal rates both directions are false positives."""
    for_b, for_a = int(for_b.sum()), int(for_a.sum())
    if cell.diff == 0:
        return {"false_positive_k": for_b + for_a}
    return {"power_k": for_b, "wrong_way_k": for_a}


def _first(hit):
    """Index of the first True per row, or the last column where there is none."""
    return np.where(hit.any(axis=1), hit.argmax(axis=1), hit.shape[1] - 1)


def _stopping(cell, b, c):
    looks = np.arange(LOOK_EVERY, cell.tasks + 1, LOOK_EVERY)
    verdicts = es.decide_many(b[:, looks - 1], c[:, looks - 1], looks[None, :])
    end = _first((verdicts == FOR_B) | (verdicts == NO_DIFFERENCE))
    final = verdicts[np.arange(len(end)), end]
    row = _test(cell, final == FOR_B, np.zeros(len(end), dtype=bool))
    row.pop("wrong_way_k", None)  # the rule never decides for A
    row["no_difference_k"] = int((final == NO_DIFFERENCE).sum())
    row["tasks_sum"] = int(looks[end].sum())
    return row


def _every_task(cell, b, c):
    """Negative control: the exact test after every task, stop at the first p <= 0.05."""
    hit = _mcnemar_table()[b, c] <= ALPHA
    end = _first(hit)
    rows = np.arange(len(end))
    found, ahead = hit[rows, end], b[rows, end] > c[rows, end]
    row = _test(cell, found & ahead, found & ~ahead)
    row["tasks_sum"] = int((end + 1).sum())
    return row


def score_block(cell, passed):
    """{method: counts and sums} for outcomes of shape (runs, 2, tasks, trials)."""
    passes = passed.sum(axis=3, dtype=np.int64)
    a, difference = passes[:, 0], passes[:, 1] - passes[:, 0]
    truth, n, m = cell.rates[0], cell.tasks, cell.trials

    # One value per task is the first trial: fixed in advance, and its expectation is the pass rate.
    first = passed[:, :, :, 0]
    only_b, only_a = first[:, 1] & ~first[:, 0], first[:, 0] & ~first[:, 1]
    b, c = np.cumsum(only_b, axis=1, dtype=np.int64), np.cumsum(only_a, axis=1, dtype=np.int64)

    out = {
        "clopper_pearson": _interval(*es.cp_interval_many(first[:, 0].sum(axis=1), n), truth),
        "t_interval": _interval(*es.t_interval_many(a / m), truth),
        "beta_binomial": _interval(*es.beta_binomial_interval_many(a, m), truth),
        "wilson_pooled": _interval(*es.wilson_interval_many(a.sum(axis=1), n * m), truth),
    }
    total = difference.sum(axis=1)
    p_values = {
        "mcnemar": (es.mcnemar_exact_p_many(b[:, -1], c[:, -1]), b[:, -1] - c[:, -1]),
        "paired_t": (es.paired_t_many(difference / m)[1], total),
        "sign_flip": (es.sign_flip_p_many(difference, m), total),
    }
    for name, (p, ahead) in p_values.items():
        out[name] = _test(cell, (p <= ALPHA) & (ahead > 0), (p <= ALPHA) & (ahead < 0))
    # The interval that belongs to the paired t test, so that it has a width in the table.
    out["paired_t"] |= _interval(*es.t_interval_many(difference / m), cell.diff / 100)
    out["stopping_rule"] = _stopping(cell, b, c)
    out["mcnemar_every_task"] = _every_task(cell, b, c)
    return out
