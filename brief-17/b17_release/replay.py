"""Replayed synthetic requests, one at a time, through the live alias (plan step 14)."""
from .common import ALIAS, FUNCTION, InvokeError, iso


def replay(lambda_, tasks, source="replay", qualifier=ALIAS):
    """Return the answered rows, the invocation errors and the answers without a log."""
    rows, errors, unlogged = [], 0, 0
    for task in tasks:
        try:
            response = lambda_.invoke(FUNCTION, qualifier, {"source": source, "tasks": [task]})
        except InvokeError:
            errors += 1
            continue
        rows.extend(response["results"])
        if response.get("log_key") is None:
            unlogged += len(response["results"])
    return {"rows": rows, "errors": errors, "unlogged": unlogged}


def delayed_labels(rows, labels, clock):
    """One label line per answered request whose task has a label."""
    stamp = iso(clock.now())
    return [{"request_id": row["request_id"], "label_observed": labels[row["task_id"]],
             "labelled_at": stamp} for row in rows if row["task_id"] in labels]
