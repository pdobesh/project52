"""The only place where a label line becomes an input of the monitor.

A label of batch b is known LABEL_DELAY batches (days) later: `labelled_at` is the midnight that starts
the day of batch b + LABEL_DELAY, taken from the rows' own `occurred_at`, never from a clock.
"""

import datetime
import hashlib

from b19_monitor.constants import LABEL_DELAY


class LabelError(ValueError):
    pass


def request_id(taskset_id, task_id):
    return hashlib.sha256(f"{taskset_id}/request/{task_id}".encode("utf-8")).hexdigest()[:16]


def labelled_at(log_rows):
    days = {row["occurred_at"][:10] for row in log_rows}
    if len(days) != 1:
        raise LabelError("the rows of one batch must lie in one UTC day")
    day = datetime.date.fromisoformat(days.pop()) + datetime.timedelta(days=LABEL_DELAY)
    return f"{day.isoformat()}T00:00:00Z"


def for_batch(taskset_id, log_rows, label_rows, batch_no):
    """Delayed label lines of batch `batch_no`, in the order of its log rows.

    `log_rows` are the inference-log rows of that batch and `label_rows` its label lines; both must cover
    the same tasks, each exactly once.
    """
    if batch_no < 0:
        raise LabelError("batch number below zero")
    if not log_rows:
        if label_rows:
            raise LabelError("labels without predictions")
        return []
    observed = {}
    for row in label_rows:
        if row["task_id"] in observed:
            raise LabelError("duplicate label")
        observed[row["task_id"]] = row["label_observed"]
    stamp = labelled_at(log_rows)
    out, seen = [], set()
    for row in log_rows:
        task_id = row["task_id"]
        if task_id in seen:
            raise LabelError("duplicate prediction")
        seen.add(task_id)
        if row["request_id"] != request_id(taskset_id, task_id):
            raise LabelError("request_id does not match the task set")
        if task_id not in observed:
            raise LabelError("missing label")
        out.append({"request_id": row["request_id"], "label_observed": observed[task_id], "labelled_at": stamp})
    if len(observed) != len(seen):
        raise LabelError("label without a prediction")
    return out
