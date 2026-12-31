"""The replay against the real decision function and a stand-in for S3, SSM, DynamoDB and the schedule."""
import io
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import jsonschema
import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "ops"))

import replay  # noqa: E402
from b18_audit import streams  # noqa: E402
from b18_audit.handler import Auditor  # noqa: E402
from b18_decide.canon import sha256_obj  # noqa: E402
from b18_decide.handler import Decider  # noqa: E402

LENGTH = 300
CLASSES = ("cpu_saturation", "memory_leak", "crash_loop", "error_burst", "latency_regression", "queue_lag")
TASKSET, ARTEFACT, PLAN = "a" * 64, "b" * 64, "c" * 64
POLICY = {
    "schema": "b18-policy/v1", "certified": True, "cutoff": 0.5, "x": 0.1, "delta": 0.05,
    "taskset_sha256": TASKSET, "artefact_sha256": ARTEFACT, "plan_sha256": PLAN, "rules_id": "rules-v1",
}
GOLDEN = f"{LENGTH:016x}"


def make_inputs():
    rng = np.random.default_rng(8)
    tasks, by_task, labels = {}, {}, {}
    for i in range(LENGTH + 1):
        name = f"{i:016x}"
        label = str(rng.choice(CLASSES))
        pred = label if rng.random() > 0.05 else "queue_lag"
        tasks[name] = {
            "task_id": name, "group_id": name, "variant_no": 1, "service": "api", "summary": "api: 12 minutes",
            "split": "test" if i < LENGTH else "calibration", "ts": "2027-01-04T08:15:00Z",
            **{f"x_{n:02d}": 0.5 for n in range(1, 11)}, **{f"f_{n:02d}": -0.5 for n in range(1, 7)},
        }
        p_max = round(float(rng.uniform(0.4, 1.0)), 6)
        by_task[name] = [
            {"taskset_sha256": TASKSET, "task_id": name, "split": tasks[name]["split"], "arm": arm,
             "model_id": f"{arm}-v1", "artefact_sha256": ARTEFACT if arm == "model" else None,
             "config_hash": None, "trial_no": 1, "pred": pred, "p": None,
             "p_max": p_max if arm == "model" else None, "run_id": "b17-20270112T101500Z-1a2b3c4d"}
            for arm in ("model", "rules")
        ]
        labels[name] = {"task_id": name, "label_observed": label, "ambiguous": False}
    return tasks, by_task, labels


TASKS, BY_TASK, LABELS = make_inputs()
ORDER = [name for name in TASKS if name != GOLDEN]
ORDERS = streams.stream_orders(ORDER)
AUDIT_LABELS = streams.index_labels(
    streams.audit_labels(LABELS, ORDERS, streams.drill_manifest(swap_after=LENGTH // 2)))
OFFLINE = replay.offline_drill(TASKS, BY_TASK, ORDER, LABELS, POLICY)


class FakeClock:
    def __init__(self):
        self.seconds, self.waiters = 0.0, []

    def monotonic(self):
        return self.seconds

    def now(self):
        return datetime(2027, 2, 1, 23, 30, tzinfo=timezone.utc) + timedelta(seconds=self.seconds)

    def sleep(self, seconds):
        self.seconds += seconds
        for waiter in self.waiters:
            waiter()


class Refused(Exception):
    def __init__(self, code):
        super().__init__("arn:aws:lambda:eu-north-1:<ACCT>:function:x")
        self.response = {"Error": {"Code": code}}


class FakeAws:
    """S3, SSM and DynamoDB in memory. Both functions run their real code; the audit looks every `every` s."""

    def __init__(self, clock, every=7.0):
        self.clock, self.every, self.last = clock, every, -1e9
        self.objects, self.mode, self.calls, self.fail = {}, "escalate_all", 0, {}
        self.decider = Decider(self, self, self, "bucket", "table", "mode", POLICY,
                               wall=lambda: clock.now().timestamp(), mono=clock.monotonic, log=lambda _: None)
        self.auditor = Auditor(self, self, "bucket", "mode", AUDIT_LABELS, LENGTH, now=clock.now,
                               mono=clock.monotonic, sleep=None, log=lambda _: None)
        clock.waiters.append(self.audit)

    def audit(self):
        if self.clock.seconds - self.last >= self.every:
            self.last = self.clock.seconds
            self.auditor.look()

    def get_parameter(self, Name):
        return {"Parameter": {"Value": self.mode, "Version": 1}}

    def put_parameter(self, Value, **_):
        self.mode = Value

    def put_object(self, Key, Body, **_):
        if Key in self.objects:
            raise Refused("PreconditionFailed")
        self.objects[Key] = Body

    def get_object(self, Key, **_):
        return {"Body": io.BytesIO(self.objects[Key])}

    def list_objects_v2(self, Prefix, StartAfter="", **_):
        keys = sorted(key for key in self.objects if key.startswith(Prefix) and key > StartAfter)
        return {"Contents": [{"Key": key} for key in keys]}

    def put_item(self, **_):
        pass

    def invoke(self, payload):
        self.calls += 1
        if self.fail.get(self.calls):
            raise Refused(self.fail[self.calls])
        self.clock.seconds += 0.1
        return self.decider.handle(json.loads(json.dumps(payload)))

    def records(self, run_id):
        return [json.loads(line) for key, body in self.objects.items()
                if key.startswith("decisions/") and run_id in key for line in body.decode().splitlines()]

    def state(self, run_id):
        keys = [key for key in self.objects if key.startswith(f"audit/{run_id}/")]
        return json.loads(self.objects[max(keys)]) if keys else None


def send(tmp_path, client=None, **options):
    clock = client.clock if client else FakeClock()
    client = client or FakeAws(clock)
    done = replay.send_all(client, clock, ORDERS, TASKS, BY_TASK, GOLDEN, tmp_path, **options)
    return client, done


def report(tmp_path, offline=OFFLINE):
    return replay.report(offline, tmp_path, LABELS, ORDER, sha256_obj(POLICY), PLAN, TASKSET)


@pytest.fixture(scope="module")
def live(tmp_path_factory):
    work = tmp_path_factory.mktemp("work")
    # 300 tasks instead of 1,000: a slower pace keeps the time after the swap at about 50 s.
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(replay, "PACE_S", 3.0)
        client, done = send(work, max_minutes=1e6)
    return work, client, done


def test_offline_drill_has_both_kinds_and_some_alarms():
    kinds = [row["kind"] for row in OFFLINE]
    assert kinds.count("drill") == kinds.count("control") == 20
    assert any(row["alarm_seq"] for row in OFFLINE) and any(row["alarm_seq"] is None for row in OFFLINE)


def test_live_positions_equal_offline_in_40_of_40(live):
    work, client, done = live
    rows, detail = report(work)
    assert done == (40, 40) and detail["summary"]["equal_offline"] == 40
    assert client.calls == 40 * (LENGTH // 10 + 1) + 1
    assert len(rows) == 40 and detail["summary"]["automated_late"] == 0


def test_every_live_record_names_the_four_digests(live):
    detail = report(live[0])[1]
    assert detail["records"]["of"] > 0 and detail["records"]["traced"] == detail["records"]["of"]
    other = replay.traced([{"policy_sha256": "x"}], {"policy_sha256": "y"})
    assert other == 0


def test_one_moved_position_is_found(live):
    moved = [dict(row) for row in OFFLINE]
    target = next(row for row in moved if row["alarm_seq"])
    target["alarm_seq"] += 1
    assert report(live[0], moved)[1]["summary"]["equal_offline"] == 39


def test_the_fallback_stops_the_automation(live):
    streams_ = report(live[0])[1]["streams"]
    plain = {row["stream_id"]: row["automated_after_alarm"] for row in OFFLINE}
    alarmed = [row for row in streams_ if row["alarm_seq"]]
    assert sum(row["automated_after_alarm"] for row in alarmed) < sum(plain[r["stream_id"]] for r in alarmed)


def test_result_lines_follow_the_schema(live):
    rows, _ = report(live[0])
    path = ROOT.parent / "brief-16" / "contracts" / "eval-result-v1.schema.json"
    if not path.exists():
        pytest.skip("the schema of Brief 16 is not there")
    schema = json.loads(path.read_text(encoding="utf-8"))
    for row in rows:
        jsonschema.validate(row, schema)
    keys = {(row["suite_id"], row["task_id"], row["arm"], row["trial_no"]) for row in rows}
    assert len(keys) == len(rows)


def test_requests_hold_no_hint():
    text = json.dumps(replay.batches(ORDER, TASKS, {task: [] for task in ORDER}))
    assert not any(word in text for word in (*CLASSES, "drill", "control", "label", "ambiguous"))


def test_digest_check_escalates(live):
    record = replay.read_json(live[0] / "digest-check.json")
    assert (record["decision"], record["reason"]) == ("escalate", "model_digest_mismatch")
    assert record["mode"] == "certified"


def test_finished_streams_are_not_sent_again(live):
    work, client, _ = live
    before = client.calls
    assert send(work, client, max_minutes=1e6)[1] == (40, 40)
    assert client.calls == before


def test_limit_and_time_stop_between_streams(tmp_path):
    client, done = send(tmp_path, limit=2)
    assert done == (2, 40)
    assert send(tmp_path, client, max_minutes=0.5)[1][0] == 3


def test_a_failed_batch_is_repeated(tmp_path):
    client = FakeAws(FakeClock())
    client.fail = {5: "TooManyRequestsException", 6: "TooManyRequestsException"}
    assert send(tmp_path, client, limit=1)[1] == (1, 40)


def test_a_dead_function_stops_the_replay_without_an_account_id(tmp_path):
    client = FakeAws(FakeClock())
    client.fail = {number: "AccessDeniedException" for number in range(5, 8)}
    with pytest.raises(replay.ReplayError):
        send(tmp_path, client, limit=1)
    saved = (tmp_path / f"{next(iter(ORDERS))}.1.json").read_text(encoding="utf-8")
    assert "AccessDeniedException" in saved and "arn:" not in saved
    # The next start makes a second attempt; the first stays in the table as "no_answer".
    client.fail = {}
    assert send(tmp_path, client, limit=1)[1] == (1, 40)
    rows, detail = report(tmp_path)
    assert [(row["trial_no"], row["outcome"] == "no_answer") for row in rows] == [(1, True), (2, False)]
    assert detail["summary"]["finished"] == 1


def test_an_audit_that_never_opens_the_stream(tmp_path):
    client = FakeAws(FakeClock(), every=1e9)
    client.last = 0.0
    with pytest.raises(replay.ReplayError):
        send(tmp_path, client, limit=1)
    assert client.calls == 1


def test_a_disturbed_mode_repeats_the_stream_and_three_attempts_are_the_end(tmp_path):
    client = FakeAws(FakeClock())
    real = client.get_parameter
    client.get_parameter = lambda Name: {"Parameter": {"Value": "broken"}} if 60 < client.clock.seconds < 75 \
        else real(Name)
    client.clock.seconds = 30.0
    assert send(tmp_path, client, limit=2)[1] == (1, 40)
    assert [a["status"] for a in replay.attempts_of(tmp_path, next(iter(ORDERS)))] == ["invalid", "complete"]
    client.get_parameter = lambda Name: {"Parameter": {"Value": "broken"}}
    with pytest.raises(replay.ReplayError, match="after 3 attempts"):
        send(tmp_path, client)


@pytest.mark.parametrize(("kind", "alarm", "expected"), [
    ("drill", 501, "correct"), ("drill", 500, "wrong"), ("drill", None, "wrong"),
    ("control", None, "correct"), ("control", 700, "wrong"),
])
def test_outcome(kind, alarm, expected):
    assert replay.outcome_of(kind, 500 if kind == "drill" else None, alarm) == expected


def test_late_automation_is_a_violation():
    state = {"alarm_seq": 5, "mode_set_at": "2027-02-01T10:00:00Z"}
    row = {"decision": "automate", "seq_no": 6, "decided_at": "2027-02-01T10:00:09.500Z"}
    assert replay.late_automations([row], state) == 0
    assert replay.late_automations([{**row, "decided_at": "2027-02-01T10:00:12.000Z"}], state) == 1


def test_commands_from_files(tmp_path):
    (tmp_path / "tasks.ndjson").write_bytes(streams.ndjson_bytes(TASKS.values()))
    (tmp_path / "labels.ndjson").write_bytes(streams.ndjson_bytes(LABELS.values()))
    (tmp_path / "p.ndjson").write_bytes(streams.ndjson_bytes(r for rows in BY_TASK.values() for r in rows))
    (tmp_path / "golden.txt").write_text(GOLDEN + "\n", encoding="utf-8")
    replay.write_json(tmp_path / "policy.json", POLICY)
    base = ["--taskset", str(tmp_path), "--policy", str(tmp_path / "policy.json")]
    offline, predictions = str(tmp_path / "offline.json"), ["--predictions", str(tmp_path / "p.ndjson")]
    replay.run(replay.parser().parse_args(["offline", *base, *predictions, "--out", offline]))
    assert replay.read_json(offline)["streams"] == OFFLINE
    clock = FakeClock()
    replay.run(replay.parser().parse_args(
        ["send", *base, *predictions, "--golden", str(tmp_path / "golden.txt"), "--work", str(tmp_path / "w"),
         "--limit", "1"]), FakeAws(clock), clock)
    out = tmp_path / "results" / "b18-drill.ndjson"
    replay.run(replay.parser().parse_args(
        ["report", *base, "--offline", offline, "--work", str(tmp_path / "w"), "--rows", str(out),
         "--out", str(tmp_path / "detail.json")]))
    assert out.read_bytes().count(b"\n") == 1 and b"\r" not in out.read_bytes()
