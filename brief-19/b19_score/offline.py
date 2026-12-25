"""Offline run of one stream through the scorer and the monitor's own `process_batch`."""

from b19_monitor import monitor, scorer
from b19_monitor.constants import LABEL_DELAY

from . import delayed_labels


def scored_batches(batches, model, taskset_id):
    """Yield (batch_no, log rows, delayed labels due in that batch) from (tasks, labels) pairs.

    A label is converted only when it becomes due, so the labels of the last LABEL_DELAY batches of a
    stream are never used.
    """
    waiting = {}
    for batch_no, (tasks, labels) in enumerate(batches):
        rows = scorer.score_tasks(model, tasks, taskset_id)
        waiting[batch_no] = (rows, labels)
        due = waiting.pop(batch_no - LABEL_DELAY, None)
        label_rows = [] if due is None else delayed_labels.for_batch(taskset_id, *due, batch_no - LABEL_DELAY)
        yield batch_no, rows, label_rows


def run_stream(batches, model, reference, thresholds, taskset_id):
    """(alarms, final state) of one stream, starting from the empty state."""
    state, alarms = None, []
    for batch_no, rows, label_rows in scored_batches(batches, model, taskset_id):
        state, new = monitor.process_batch(batch_no, rows, label_rows, state, thresholds, reference)
        alarms.extend(new)
    return alarms, state
