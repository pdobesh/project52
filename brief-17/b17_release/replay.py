"""Replayed synthetic requests, one at a time, through the live alias (plan step 14)."""
from .common import ALIAS, FUNCTION, InvokeError, iso


def replay(lambda_, tasks, source="replay", qualifier=ALIAS):
    """Return the answered rows, the invocation errors, the answers without a log and the log keys."""
    rows, errors, unlogged, log_keys = [], 0, 0, []
    for task in tasks:
        try:
            response = lambda_.invoke(FUNCTION, qualifier, {"source": source, "tasks": [task]})
        except InvokeError:
            errors += 1
            continue
        rows.extend(response["results"])
        if response.get("log_key") is None:
            unlogged += len(response["results"])
        else:
            log_keys.append(response["log_key"])
    return {"rows": rows, "errors": errors, "unlogged": unlogged, "log_keys": log_keys}


def delayed_labels(rows, labels, clock):
    """One label line per answered request whose task has a label."""
    stamp = iso(clock.now())
    return [{"request_id": row["request_id"], "label_observed": labels[row["task_id"]],
             "labelled_at": stamp} for row in rows if row["task_id"] in labels]
