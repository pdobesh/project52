"""The drill streams, the separation of their three outputs, and the state machine of the audit."""
import hashlib
import json
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from b18_audit import streams  # noqa: E402
from b18_certify.errors import task_errors  # noqa: E402

CLASSES = ("cpu_saturation", "memory_leak", "crash_loop", "error_burst", "latency_regression", "queue_lag")
TASKS = [f"{i:016x}" for i in range(1000)]
RNG = np.random.default_rng(5)
LABELS = {
    task: {"task_id": task, "ambiguous": bool(RNG.random() < 0.05),
           "label_observed": str(RNG.choice(CLASSES, p=[0.30, 0.22, 0.18, 0.14, 0.10, 0.06]))}
    for task in TASKS
}
ORDERS = streams.stream_orders(TASKS)
MANIFEST = streams.drill_manifest()
AUDIT = streams.audit_labels(LABELS, ORDERS, MANIFEST)
INDEX = streams.index_labels(AUDIT)
RUN_ID = "b18-20270201T101500Z-"


def records_of(entry, wrong=lambda seq_no: False, automate=lambda seq_no: True):
    """Decisions that answer the unswapped label, except where `wrong` says so."""
    rows = []
    for seq_no, task in enumerate(ORDERS[entry["stream_id"]], 1):
        label = LABELS[task]["label_observed"]
        go = automate(seq_no)
        rows.append({
            "seq_no": seq_no, "task_id": task, "mode": "certified", "score": 0.9,
            "decision": "automate" if go else "escalate",
            "answer": ("wrong" if wrong(seq_no) else label) if go else None,
        })
    return rows


def run(entry, records):
    key = streams.stream_key(entry["stream_id"])
    return streams.advance(streams.open_state(RUN_ID + key), records, INDEX[key])


DRILL = next(entry for entry in MANIFEST if entry["kind"] == "drill")
CONTROL = next(entry for entry in MANIFEST if entry["kind"] == "control")


def test_seed_rule_matches_the_interfaces():
    seed = streams.seed_for(20270101, "triage", "triage-v1", "group", "0")
    assert seed == 6206899187888021546
    assert np.random.Generator(np.random.PCG64(seed)).standard_normal() == pytest.approx(0.623733, abs=1e-6)


def test_forty_streams_of_all_tasks():
    assert len(ORDERS) == 40 and len({streams.stream_key(name) for name in ORDERS}) == 40
    assert all(sorted(order) == TASKS for order in ORDERS.values())
    assert len({tuple(order) for order in ORDERS.values()}) == 40
    assert [entry["kind"] for entry in MANIFEST].count("drill") == 20
    assert [entry["stream_id"] for entry in MANIFEST] == list(ORDERS)


def test_kinds_are_mixed():
    kinds = [entry["kind"] for entry in MANIFEST]
    assert kinds[:20].count("drill") not in (0, 20)


def test_same_seed_same_bytes_and_other_seed_other_bytes():
    again = streams.audit_labels(LABELS, streams.stream_orders(reversed(TASKS)), streams.drill_manifest())
    assert streams.ndjson_bytes(again) == streams.ndjson_bytes(AUDIT)
    assert streams.stream_orders(TASKS, root_seed=1) != ORDERS


def test_about_half_of_the_positions_are_audited():
    sizes = [len(rows) for rows in INDEX.values()]
    assert all(430 <= size <= 570 for size in sizes)
    assert abs(sum(sizes) / 40_000 - 0.5) < 0.01


def test_swap_starts_after_500_and_touches_two_classes_only():
    drills = {streams.stream_key(e["stream_id"]) for e in MANIFEST if e["kind"] == "drill"}
    changed = 0
    for row in AUDIT:
        before = LABELS[row["task_id"]]
        assert row["ambiguous"] == before["ambiguous"]
        if row["stream_key"] in drills and row["seq_no"] > 500 and before["label_observed"] in streams.SWAP:
            assert row["label_observed"] == streams.SWAP[before["label_observed"]]
            changed += 1
        else:
            assert row["label_observed"] == before["label_observed"]
    assert changed > 1000


def test_the_order_holds_no_hint():
    text = json.dumps(ORDERS)
    assert not any(word in text for word in (*CLASSES, "drill", "control", "swap", "label"))
    assert set(AUDIT[0]) == {"stream_key", "seq_no", "task_id", "label_observed", "ambiguous"}


def test_error_rule_equals_the_certificate():
    for answer in ("queue_lag", "memory_leak"):
        for ambiguous in (True, False):
            label = {"label_observed": "queue_lag", "ambiguous": ambiguous}
            row = {"task_id": "t", "trial_no": 1, "pred": answer, "arm": "model",
                   "taskset_sha256": "a", "model_id": "m", "artefact_sha256": "b"}
            assert streams.decision_wrong(answer, label) == task_errors([row], {"t": label})["t"]


def test_drill_stream_alarms_and_control_stream_does_not():
    # Ambiguous tasks alone give an error rate of about 0.05; the swap adds about 0.24.
    drill, control = run(DRILL, records_of(DRILL)), run(CONTROL, records_of(CONTROL))
    assert drill["alarm_seq"] > 500 and drill["status"] == "complete"
    assert streams.wanted_mode(drill) == "escalate_all"
    assert control["alarm_seq"] is None and control["status"] == "complete"
    assert streams.wanted_mode(control) == "certified"


@pytest.mark.parametrize("size", [1, 10, 70, 999])
def test_position_does_not_depend_on_the_schedule(size):
    records, key = records_of(DRILL), streams.stream_key(DRILL["stream_id"])
    state = streams.open_state(RUN_ID + key)
    for end in range(size, 1000 + size, size):
        state = json.loads(json.dumps(streams.advance(state, records[:end], INDEX[key])))
    assert state == run(DRILL, records)


def test_arrival_order_does_not_matter_but_stream_order_does():
    records = records_of(DRILL)
    assert run(DRILL, records[::-1]) == run(DRILL, records)
    swapped = [dict(row) for row in records]
    swapped[0]["seq_no"], swapped[1]["seq_no"] = 2, 1
    changed = run(DRILL, swapped)
    assert (changed["prefix_sha256"], changed["status"]) != (run(DRILL, records)["prefix_sha256"], "complete")


def test_a_gap_stops_the_audit_until_it_is_filled():
    records, key = records_of(CONTROL), streams.stream_key(CONTROL["stream_id"])
    state = run(CONTROL, records[:290] + records[300:])
    assert state["last_seq"] == 290 and state["status"] == "open"
    assert streams.advance(state, records, INDEX[key]) == run(CONTROL, records)


def test_another_mode_before_the_alarm_makes_the_stream_invalid():
    records = records_of(DRILL)
    alarm = run(DRILL, records)["alarm_seq"]
    before, after = [dict(row) for row in records], [dict(row) for row in records]
    before[alarm - 2].update(mode="unreadable", decision="escalate", answer=None)
    after[alarm].update(mode="escalate_all", decision="escalate", answer=None)
    assert run(DRILL, before)["reason"] == "mode_before_alarm"
    assert streams.wanted_mode(run(DRILL, before)) == "escalate_all"
    assert run(DRILL, after)["alarm_seq"] == alarm and run(DRILL, after)["status"] == "complete"


def test_another_task_at_an_audited_position_is_invalid():
    records, key = records_of(CONTROL), streams.stream_key(CONTROL["stream_id"])
    records[min(INDEX[key]) - 1]["task_id"] = "f" * 16
    assert run(CONTROL, records)["reason"] == "task_mismatch"


def test_the_opening_request_is_no_part_of_the_stream():
    opening = {"seq_no": streams.OPENING_SEQ, "task_id": "0" * 16, "mode": "escalate_all",
               "decision": "escalate", "answer": None, "score": None}
    records = records_of(CONTROL)
    assert run(CONTROL, [opening])["last_seq"] == 0
    assert run(CONTROL, [opening, *records]) == run(CONTROL, records)


def test_automations_after_the_alarm_are_counted():
    state = run(DRILL, records_of(DRILL, automate=lambda seq_no: seq_no <= 950))
    assert state["automated_after_alarm"] == 950 - state["alarm_seq"]


def test_runtime_part_needs_no_numpy():
    code = "import sys; sys.modules['numpy'] = None; from b18_audit import streams; streams.open_state('b18-x-0123abcd')"
    subprocess.run([sys.executable, "-c", code], cwd=ROOT, check=True)


def test_command_writes_the_audit_labels(tmp_path, capsys):
    rows = [{"task_id": task, "split": "test"} for task in TASKS[:60]]
    rows += [{"task_id": "e" * 16, "split": "calibration"}]
    (tmp_path / "tasks.ndjson").write_bytes(streams.ndjson_bytes(rows))
    extra = {"task_id": "e" * 16, "ambiguous": False, "label_observed": "queue_lag"}
    (tmp_path / "labels.ndjson").write_bytes(streams.ndjson_bytes([*LABELS.values(), extra]))
    out = tmp_path / "out.ndjson"
    streams.main(["audit-labels", "--taskset", str(tmp_path), "--out", str(out)])
    data = out.read_bytes()
    assert capsys.readouterr().out.strip() == hashlib.sha256(data).hexdigest()
    assert b"\r" not in data and b"e" * 16 not in data
    assert max(json.loads(line)["seq_no"] for line in data.splitlines()) <= 60
