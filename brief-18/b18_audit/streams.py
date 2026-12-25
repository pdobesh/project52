"""The 40 drill streams, their audit labels, and the pure state machine of the audit.

Two parts. The generator needs numpy and runs in CI, in the package build and on the owner's machine.
The state machine is standard library only: `rl-ds-audit` and the offline drill run the same code, so
the position of an alarm depends on the order of the decisions and never on the schedule.

Three separate outputs, because no reader may see more than it needs:
- the order (`stream_orders`) goes to the replay: no kind, no label, no choice of audits;
- the audit labels (`audit_labels`) go into the package of `rl-ds-audit` only. The swap is already in
  them, so the function does not know which stream is a drill stream;
- the manifest (`drill_manifest`) goes to the report only.

    python -m b18_audit.streams audit-labels --taskset <folder> --out <file>
"""

import argparse
import hashlib
import json
from pathlib import Path

from b18_audit.cusum import Cusum

ROOT_SEED = 20270101
FAMILY = "triage"
TASKSET_ID = "triage-v1"
STREAMS_PER_KIND = 20
LENGTH = 1000
SWAP_AFTER = 500
AUDIT_SHARE = 0.5
SWAP = {"error_burst": "latency_regression", "latency_regression": "error_burst"}

CERTIFIED = "certified"
ESCALATE_ALL = "escalate_all"
OPENING_SEQ = 9999  # batch and position of the opening request; it is no part of the stream


# Generator

def seed_for(root_seed, *path):
    key = "/".join([str(root_seed), *path]).encode()
    return int.from_bytes(hashlib.sha256(key).digest()[:8], "big")


def _uniforms(purpose, index, size, root_seed):
    import numpy as np

    seed = seed_for(root_seed, FAMILY, TASKSET_ID, purpose, str(index))
    return np.random.Generator(np.random.PCG64(seed)).random(size)


def _ranked(purpose, index, size, root_seed):
    return [int(i) for i in _uniforms(purpose, index, size, root_seed).argsort(kind="stable")]


def stream_id(index):
    return hashlib.sha256(f"{TASKSET_ID}/b18-stream/{index}".encode()).hexdigest()[:16]


def stream_key(value):
    """The first 8 hex characters of a stream ID: the suffix of the `run_id` of its replay."""
    return value[:8]


def stream_orders(task_ids, streams=2 * STREAMS_PER_KIND, root_seed=ROOT_SEED):
    """`{stream_id: [task_id, ...]}` in the order of the replay; position 1 is the first element."""
    base = sorted(task_ids)
    if len(set(base)) != len(base) or not base:
        raise ValueError("task IDs must be unique and not empty")
    return {
        stream_id(index): [base[i] for i in _ranked("b18-stream-order", index, len(base), root_seed)]
        for index in range(streams)
    }


def drill_manifest(streams_per_kind=STREAMS_PER_KIND, swap_after=SWAP_AFTER, root_seed=ROOT_SEED):
    """Which stream is which. For the report only, never for the replay or a function."""
    drills = set(_ranked("b18-stream-kind", 0, 2 * streams_per_kind, root_seed)[:streams_per_kind])
    return [
        {
            "stream_id": stream_id(index),
            "kind": "drill" if index in drills else "control",
            "swap_after": swap_after if index in drills else None,
        }
        for index in range(2 * streams_per_kind)
    ]


def audit_labels(labels_by_id, orders, manifest, root_seed=ROOT_SEED):
    """One line per position chosen for audit, with the truth that holds at that position.

    The choice depends on the position alone: not on the answer, the mode or the time.
    """
    rows = []
    for index, entry in enumerate(manifest):
        order = orders[entry["stream_id"]]
        draws = _uniforms("b18-audit", index, len(order), root_seed)
        for seq_no, task in enumerate(order, 1):
            if draws[seq_no - 1] >= AUDIT_SHARE:
                continue
            observed = labels_by_id[task]["label_observed"]
            if entry["kind"] == "drill" and seq_no > entry["swap_after"]:
                observed = SWAP.get(observed, observed)
            rows.append({
                "ambiguous": labels_by_id[task]["ambiguous"],
                "label_observed": observed,
                "seq_no": seq_no,
                "stream_key": stream_key(entry["stream_id"]),
                "task_id": task,
            })
    return rows


def index_labels(rows):
    """`{stream_key: {seq_no: line}}`, the form `advance` takes."""
    index = {}
    for row in rows:
        stream = index.setdefault(row["stream_key"], {})
        if row["seq_no"] in stream:
            raise ValueError("two audit labels for one position")
        stream[row["seq_no"]] = row
    return index


# State machine of the audit

def open_state(run_id, length=LENGTH):
    """Reset for a new stream: an empty chart. The caller sets the mode with `wanted_mode`."""
    return {
        "run_id": run_id,
        "stream_key": run_id.rsplit("-", 1)[-1],
        "length": length,
        "status": "open",
        "reason": None,
        "last_seq": 0,
        "chart": Cusum().state(),
        "alarm_seq": None,
        "automated": 0,
        "automated_after_alarm": 0,
        "prefix_sha256": hashlib.sha256(b"").hexdigest(),
    }


def decision_wrong(answer, label):
    """The error rule of the plan for one audited decision."""
    return bool(label["ambiguous"]) or answer != label["label_observed"]


def _chain(previous, record):
    values = [record[name] for name in ("seq_no", "task_id", "decision", "answer", "score")]
    line = json.dumps(values, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256((previous + line).encode()).hexdigest()


def advance(state, records, labels):
    """The state after the decision records that continue it. Pure: the input state is not changed.

    `labels` is the entry of `index_labels` for this stream. Only the unbroken run of `seq_no` counts:
    at a gap the audit waits, a record seen before is ignored, and the opening request lies beyond the
    end of every stream. So any split of the records into calls gives the same state.
    `prefix_sha256` covers every record up to the alarm, or all of them.
    """
    state = dict(state)
    chart = Cusum().restore(state["chart"])
    for record in sorted(records, key=lambda row: row["seq_no"]):
        if state["status"] in ("invalid", "complete"):
            break
        if record["seq_no"] <= state["last_seq"]:
            continue
        if record["seq_no"] != state["last_seq"] + 1:
            break
        automated = record["decision"] == "automate"
        if state["alarm_seq"] is None:
            label = labels.get(record["seq_no"])
            if record["mode"] != CERTIFIED:
                state.update(status="invalid", reason="mode_before_alarm")
                break
            if label is not None and label["task_id"] != record["task_id"]:
                state.update(status="invalid", reason="task_mismatch")
                break
            state["prefix_sha256"] = _chain(state["prefix_sha256"], record)
            if automated and label is not None and chart.update(
                decision_wrong(record["answer"], label)
            ):
                state["alarm_seq"] = record["seq_no"]
        else:
            state["automated_after_alarm"] += automated
        state["automated"] += automated
        state["last_seq"] = record["seq_no"]
        state["status"] = "open" if state["alarm_seq"] is None else "alarm"
        if state["last_seq"] == state["length"]:
            state["status"] = "complete"
    state["chart"] = chart.state()
    return state


def wanted_mode(state):
    """What `/rl/ds/cascade/mode` must hold: anything but a clean chart means escalate all."""
    clean = state["status"] in ("open", "complete") and state["alarm_seq"] is None
    return CERTIFIED if clean else ESCALATE_ALL


# Files

def read_ndjson(path):
    with open(path, encoding="utf-8") as lines:
        return [json.loads(line) for line in lines if line.strip()]


def ndjson_bytes(rows):
    return "".join(
        json.dumps(row, sort_keys=True, ensure_ascii=False, separators=(",", ":")) + "\n" for row in rows
    ).encode("utf-8")


def task_ids_of(taskset, split="test"):
    return [row["task_id"] for row in read_ndjson(Path(taskset) / "tasks.ndjson") if row["split"] == split]


def build_audit_labels(taskset, split="test"):
    """The audit label lines of all streams from a task-set folder."""
    task_ids = task_ids_of(taskset, split)
    wanted = set(task_ids)
    labels = {
        row["task_id"]: row
        for row in read_ndjson(Path(taskset) / "labels.ndjson") if row["task_id"] in wanted
    }
    manifest = drill_manifest(swap_after=len(task_ids) // 2)
    return audit_labels(labels, stream_orders(task_ids), manifest)


def main(argv=None):
    parser = argparse.ArgumentParser(description="Write the audit labels for the package of rl-ds-audit.")
    parser.add_argument("what", choices=["audit-labels"])
    parser.add_argument("--taskset", required=True, help="folder with tasks.ndjson and labels.ndjson")
    parser.add_argument("--out", required=True)
    args = parser.parse_args(argv)
    data = ndjson_bytes(build_audit_labels(args.taskset))
    Path(args.out).write_bytes(data)
    print(hashlib.sha256(data).hexdigest())


if __name__ == "__main__":
    main()
