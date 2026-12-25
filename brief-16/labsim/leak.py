"""Leak test: nothing but the signals may tell the class of a triage task."""

import re
from datetime import date

import numpy as np
from scipy import stats

from labsim import core
from labsim.triage import CLASSES

ALPHA = 1e-4  # per check


def _plain(text):
    return re.sub(r"[^a-z0-9]+", " ", text.lower())


def names_a_class(text):
    return any(_plain(c) in _plain(text) for c in CLASSES)


def _weekday(ts):
    return date.fromisoformat(ts[:10]).weekday()


def _chi2_p(values, classes):
    rows, columns = sorted(set(values)), sorted(set(classes))
    if len(rows) < 2 or len(columns) < 2:
        return 1.0
    table = np.zeros((len(rows), len(columns)))
    for v, c in zip(values, classes):
        table[rows.index(v), columns.index(c)] += 1
    return float(stats.chi2_contingency(table).pvalue)


def leak_findings(tasks, labels, file_names=()):
    """Return the names of the fields and properties that depend on the class; empty means none found.

    The statistics use the first variant of each group, because variants share their class.
    """
    findings = [f"file name {n}" for n in file_names if names_a_class(n)]
    for field in ("task_id", "group_id", "service", "split", "summary"):
        if any(names_a_class(str(t[field])) for t in tasks):
            findings.append(f"{field} names a class")
    if any(list(t) != sorted(t) for t in tasks):
        findings.append("key order")
    if len({frozenset(t) for t in tasks}) > 1:
        findings.append("set of keys")

    truth = {row["task_id"]: row["fault_class"] for row in labels}
    first, seen = [], set()
    for t in tasks:
        if t["group_id"] not in seen:
            seen.add(t["group_id"])
            first.append(t)
    classes = [truth[t["task_id"]] for t in first]
    n = len(first)
    categorical = {
        "task_id, first character": [t["task_id"][0] for t in first],
        "task_id, last character": [t["task_id"][-1] for t in first],
        "group_id, first character": [t["group_id"][0] for t in first],
        "group_id, last character": [t["group_id"][-1] for t in first],
        "service": [t["service"] for t in first],
        "split": [t["split"] for t in first],
        "ts, day of the week": [_weekday(t["ts"]) for t in first],
        "ts, part of the day": [int(t["ts"][11:13]) // 4 for t in first],
        "ts, last digit of the minute": [t["ts"][15] for t in first],
        "summary, duration": [int(re.findall(r"\d+", t["summary"])[-1]) // 10 for t in first],
        "row order, position": [10 * i // n for i in range(n)],
        "row order, period of six": [i % 6 for i in range(n)],
        "row order, class of the row before": classes[-1:] + classes[:-1],
    }
    findings += [name for name, values in categorical.items() if _chi2_p(values, classes) < ALPHA]
    for field in core.FINGERPRINT:
        samples = [[t[field] for t, c in zip(first, classes) if c == name] for name in sorted(set(classes))]
        if len(samples) > 1 and stats.kruskal(*samples).pvalue < ALPHA:
            findings.append(field)
    return findings
