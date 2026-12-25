"""The fresh table sets of the three families that are graded by a rate.

``sets.ndjson`` is read by the analyst and the grader, ``labels.ndjson`` by the grader only. The
tables under ``data/`` do not enter Git; ``SHA256SUMS`` lists them, so a rebuild can be compared.
"""

from __future__ import annotations

from pathlib import Path

from .rate import N_SETS
from .setfiles import order, table_set_id, write_ndjson, write_sums, write_tables

TASKSETS = {"frozen": ("analysis-fresh-v1", "fresh"),
            "dev": ("analysis-dev-fresh-v1", "dev_fresh")}


def write_fresh(source, questions, folder, purpose: str) -> list[dict]:
    """``questions`` are (task_id, candidate) of the rate families; returns the label rows."""
    taskset_id, order_purpose = TASKSETS[purpose]
    folder = Path(folder)
    pairs = [(task_id, candidate, k)
             for task_id, candidate in sorted(questions, key=lambda q: q[0])
             for k in range(N_SETS)]
    sets, labels = [], []
    for number, chosen in enumerate(order(taskset_id, order_purpose, len(pairs))):
        task_id, candidate, k = pairs[chosen]
        set_id = table_set_id(taskset_id, number)
        entries = write_tables(folder, set_id, source.fresh_tables(candidate, k))
        row = {"table_set_id": set_id, "question_id": task_id, "position": k + 1}
        sets.append({**row, "tables": entries})
        labels.append({**row, "expected_finding": candidate.expected_finding})
    for rows in (sets, labels):
        rows.sort(key=lambda r: r["table_set_id"])
    write_ndjson(folder / "sets.ndjson", sets)
    write_ndjson(folder / "labels.ndjson", labels)
    write_sums(folder)
    return labels
