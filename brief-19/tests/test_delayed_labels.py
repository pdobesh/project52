import json
from pathlib import Path

import pytest

from b19_score import delayed_labels as dl

SET = "test-set"
SCHEMA = Path(__file__).resolve().parents[2] / "brief-16" / "contracts" / "inference-log-v1.schema.json"


def batch(b, n=4):
    log, labels = [], []
    for i in range(n):
        task_id = f"{b * 100 + i:016x}"
        log.append({"task_id": task_id, "request_id": dl.request_id(SET, task_id),
                    "occurred_at": f"2027-01-{4 + b:02d}T00:{7 * i:02d}:00Z"})
        labels.append({"task_id": task_id, "label_observed": "queue_lag", "fault_class": "crash_loop"})
    return log, labels


def test_shape_order_and_time():
    log, labels = batch(2)
    out = dl.for_batch(SET, log, labels[::-1], 2)
    assert [row["request_id"] for row in out] == [row["request_id"] for row in log]
    assert {tuple(sorted(row)) for row in out} == {("label_observed", "labelled_at", "request_id")}
    assert {row["labelled_at"] for row in out} == {"2027-01-09T00:00:00Z"}


def test_labelled_at_lies_between_the_neighbouring_batches():
    stamp = dl.for_batch(SET, *batch(0), 0)[0]["labelled_at"]
    assert max(r["occurred_at"] for r in batch(2)[0]) < stamp <= min(r["occurred_at"] for r in batch(3)[0])


def test_output_matches_the_shared_schema():
    jsonschema = pytest.importorskip("jsonschema")
    schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
    for row in dl.for_batch(SET, *batch(1), 1):
        jsonschema.validate(row, schema)


@pytest.mark.parametrize("damage", ["missing", "duplicate", "extra", "wrong_id", "two_days"])
def test_bad_input_is_an_error(damage):
    log, labels = batch(0)
    if damage == "missing":
        labels = labels[:-1]
    elif damage == "duplicate":
        labels = labels + labels[:1]
    elif damage == "extra":
        labels = labels + batch(1)[1][:1]
    elif damage == "wrong_id":
        log[0]["request_id"] = "0" * 16
    else:
        log[0]["occurred_at"] = "2027-01-05T00:00:00Z"
    with pytest.raises(dl.LabelError):
        dl.for_batch(SET, log, labels, 0)
