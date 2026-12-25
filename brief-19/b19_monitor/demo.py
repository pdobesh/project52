"""Skeleton demo: replays the covariate_shift stream of the stub and prints the alarms beside its manifest.

    python -m b19_monitor.demo

Reads only the stub (fixtures/stub/) and the three JSON files of plan/. The injection manifest is opened
after the last batch. It is not part of the Lambda zip and nothing imports it.
"""

import hashlib
import json
import sys
from datetime import date, timedelta
from pathlib import Path

from b19_monitor import constants, monitor, reference, scorer

ROOT = Path(__file__).resolve().parents[1]
TASKSET_ID = "stream-stub-v1"
STREAM_INDEX = 0
HORIZON = {"gradual_ramp": 15}
DEFAULT_HORIZON = 5


class DemoError(RuntimeError):
    pass


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _listed(stub):
    """name -> sha256 of the stub files, after the manifest and SHA256SUMS agree."""
    manifest = json.loads((stub / "manifest.json").read_bytes())
    if manifest.get("taskset_id") != TASKSET_ID or "drift" in manifest.get("splits", {}):
        raise DemoError(f"the demo reads {TASKSET_ID} only")
    sums = (stub / "SHA256SUMS").read_bytes()
    if _sha256(sums) != manifest.get("taskset_sha256"):
        raise DemoError("SHA256SUMS does not match the manifest")
    listed = {}
    for line in sums.decode("utf-8").splitlines():
        digest, name = line.split("  ", 1)
        listed[name] = digest
    return listed


def _rows(stub, listed, name):
    data = (stub / name).read_bytes()
    if _sha256(data) != listed.get(name):
        raise DemoError(f"hash mismatch: {name}")
    return [json.loads(line) for line in data.splitlines()]


def _label_rows(log_rows, labels):
    """Delayed label lines of one batch: known LABEL_DELAY days after its rows."""
    observed = {row["task_id"]: row["label_observed"] for row in labels}
    day = date.fromisoformat(log_rows[0]["occurred_at"][:10]) + timedelta(days=constants.LABEL_DELAY)
    return [{"request_id": row["request_id"], "label_observed": observed[row["task_id"]],
             "labelled_at": f"{day.isoformat()}T00:00:00Z"} for row in log_rows]


def replay(root):
    """(stream_id, number of batches, thresholds, alarms, injection row)."""
    stub, plan = root / "fixtures" / "stub", root / "plan"
    listed = _listed(stub)
    model = scorer.load_model(plan / "standin-model-v1.json")
    summary = reference.load_reference(plan / "reference-summary-v1.json")
    thresholds = monitor.load_thresholds(plan / "thresholds-v1.json")
    if summary["artefact_sha256"] != model["sha256"]:
        raise DemoError("hash mismatch: the reference summary belongs to another model")
    if (thresholds.get("reference_summary_sha256") != summary["sha256"]
            or thresholds.get("model_sha256") != model["sha256"]):
        raise DemoError("hash mismatch: the thresholds belong to another model or reference summary")

    stream = hashlib.sha256(f"{TASKSET_ID}/stream/{STREAM_INDEX}".encode()).hexdigest()[:16]
    tasks = _rows(stub, listed, f"data/{stream}.tasks.ndjson")
    labels = _rows(stub, listed, f"data/{stream}.labels.ndjson")
    if any(task.get("split") == "drift" for task in tasks):
        raise DemoError("a task row belongs to the split drift")
    size = constants.BATCH_SIZE
    if not tasks or len(tasks) % size or len(labels) != len(tasks):
        raise DemoError("the stream is not whole batches with one label per task")

    state, alarms, logs = None, [], []
    n_batches = len(tasks) // size
    for batch_no in range(n_batches):
        rows = scorer.score_tasks(model, tasks[batch_no * size:(batch_no + 1) * size], TASKSET_ID)
        logs.append(rows)
        due = batch_no - constants.LABEL_DELAY
        delayed = _label_rows(logs[due], labels[due * size:(due + 1) * size]) if due >= 0 else []
        state, found = monitor.process_batch(batch_no, rows, delayed, state, thresholds, summary)
        alarms += found

    # Only now, after the last batch, is the injection opened.
    injected = [row for row in _rows(stub, listed, "injections.ndjson") if row["stream_id"] == stream]
    if len(injected) != 1:
        raise DemoError("the manifest has no single row for the stream")
    return stream, n_batches, thresholds, alarms, injected[0]


def report(stream, n_batches, thresholds, alarms, injection):
    onset = injection["onset_batch"]
    horizon = HORIZON.get(injection["type"], DEFAULT_HORIZON)
    out = [
        "Skeleton demo, synthetic data",
        f"task set: {TASKSET_ID}",
        f"stream: {stream}",
        f"batches: {n_batches} (numbered from 0)",
        f"thresholds: {thresholds['sha256'][:12]}",
    ]
    verdicts = []
    for name in constants.MONITORS:
        own = [a for a in alarms if a["monitor"] == name]
        # An alarm that rests on data before the onset is false (accuracy: by its labelled batch).
        before = sum(a["data_batch"] < onset for a in own)
        valid = next((a for a in own if a["data_batch"] >= onset and a["batch"] - onset < horizon), None)
        first = f"batch {valid['batch']}, channel {valid['channel']}" if valid else "no alarm"
        out.append(f"{name}: {first}; alarms before onset: {before}")
        if valid:
            verdict = f"{name}: r={valid['batch'] - onset + 1}"
            if name == "data-drift" and injection["expected_channels"]:
                channel = valid["channel"]
                match = channel == injection["channel"] or (
                    channel in injection["expected_channels"]
                    and valid["detail_feature"] == injection["channel"])
                verdict += f", channel {'matches' if match else 'differs'}"
            verdicts.append(verdict)
    out.append(f"injection: {injection['type']}, onset batch {onset}, size {injection['size']} "
               f"{injection['size_unit']}, channel {injection['channel']}")
    out += verdicts
    out.append("One stub stream. Not a rate.")
    return "".join(line + "\n" for line in out)


def main(root=ROOT) -> int:
    try:
        text = report(*replay(Path(root)))
    except (DemoError, OSError, ValueError, KeyError) as error:
        # No path in the message: only the kind of failure.
        print(f"demo failed: {error if isinstance(error, DemoError) else type(error).__name__}",
              file=sys.stderr)
        return 1
    sys.stdout.write(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
