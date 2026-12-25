"""rl-ds-audit around the state machine: opening, alarm, order of the two writes, races and doubles."""
import io
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from b18_audit import handler, streams  # noqa: E402

KEY, OTHER = "0123abcd", "89abcdef"
LENGTH = 40
T0 = datetime(2027, 2, 1, 12, 0, 0, tzinfo=timezone.utc)


class AwsError(Exception):
    def __init__(self, code):
        self.response = {"Error": {"Code": code}}


class World:
    """S3, SSM and the clock in memory. `trace` keeps the order of the writes."""

    def __init__(self, now=T0, page=1000):
        self.now, self.page = now, page
        self.objects, self.trace, self.log = {}, [], []
        self.mode, self.lose_next_put, self.crash_next_put = "escalate_all", False, False
        self.on_sleep = lambda: None

    def list_objects_v2(self, Bucket, Prefix, StartAfter="", ContinuationToken=""):
        assert Bucket == "runs"
        keys = [k for k in sorted(self.objects) if k.startswith(Prefix) and k > max(StartAfter, ContinuationToken)]
        part = keys[:self.page]
        answer = {"IsTruncated": len(keys) > len(part)}
        if part:
            answer |= {"Contents": [{"Key": k} for k in part], "NextContinuationToken": part[-1]}
        return answer

    def get_object(self, Bucket, Key):
        return {"Body": io.BytesIO(self.objects[Key])}

    def put_object(self, Bucket, Key, Body, IfNoneMatch, ContentType):
        assert IfNoneMatch == "*" and Key.startswith("audit/")
        if self.crash_next_put:
            self.crash_next_put = False
            raise RuntimeError("crash")
        if self.lose_next_put or Key in self.objects:
            self.lose_next_put = False
            raise AwsError("PreconditionFailed")
        self.objects[Key] = Body
        self.trace.append("state")

    def get_parameter(self, Name):
        return {"Parameter": {"Value": self.mode}}

    def put_parameter(self, Name, Value, Type, Overwrite):
        assert Name == "/rl/ds/cascade/mode" and Overwrite
        self.mode = Value
        self.trace.append(Value)

    def mono(self):
        return (self.now - T0).total_seconds()

    def sleep(self, seconds):
        self.now += timedelta(seconds=seconds)
        self.on_sleep()

    def auditor(self, length=LENGTH):
        return handler.Auditor(self, self, "runs", "/rl/ds/cascade/mode", labels(length), length,
                               now=lambda: self.now, mono=self.mono, sleep=self.sleep, log=self.log.append)

    def put_records(self, run_id, batch_no, records):
        day = f"{run_id[4:8]}-{run_id[8:10]}-{run_id[10:12]}"
        body = "".join(json.dumps(r) + "\n" for r in records)
        self.objects[f"decisions/dt={day}/{run_id}-{batch_no:04d}.ndjson"] = body.encode()

    def states(self, run_id):
        return [json.loads(self.objects[k]) for k in sorted(self.objects) if k.startswith(f"audit/{run_id}/")]


def labels(length=LENGTH):
    """Every position is audited; the truth is always queue_lag."""
    row = {"ambiguous": False, "label_observed": "queue_lag"}
    return {key: {n: {**row, "seq_no": n, "stream_key": key, "task_id": f"{n:016x}"} for n in range(1, length + 1)}
            for key in (KEY, OTHER)}


def run_id(now=T0, key=KEY):
    return f"b18-{now.strftime('%Y%m%dT%H%M%SZ')}-{key}"


def record(seq_no, right=True, **changes):
    return {"seq_no": seq_no, "task_id": f"{seq_no:016x}", "decision": "automate", "mode": "certified",
            "answer": "queue_lag" if right else "crash_loop", "score": 1.9, **changes}


def opened(world, name=None):
    """A stream with its opening batch, opened by one look."""
    name = name or run_id(world.now)
    world.put_records(name, 0, [record(0, mode="escalate_all", decision="escalate", answer=None, score=None)])
    assert world.auditor().look()["status"] == "open"
    return name


def test_nothing_to_audit_ends_at_once_and_changes_nothing():
    world = World()
    assert world.auditor().run() == {"looks": 1, "result": "no stream"}
    assert world.trace == [] and world.mode == "escalate_all"


def test_the_opening_sets_the_mode_first_and_writes_an_empty_chart():
    world = World()
    name = opened(world)
    assert world.trace == ["certified", "state"]
    state = world.states(name)[0]
    assert (state["last_seq"], state["chart"]["n"], state["alarm_seq"]) == (0, 0, None)


@pytest.mark.parametrize("key, age", [("ffffffff", 0), (KEY, 11 * 60), (KEY, -120)])
def test_an_unknown_an_old_and_a_future_stream_never_reset_the_mode(key, age):
    world = World()
    world.put_records(run_id(T0 - timedelta(seconds=age), key), 0, [record(0)])
    assert world.auditor().look() is None
    assert world.trace == [] and world.mode == "escalate_all"


def test_seven_errors_alarm_and_the_safe_mode_comes_before_the_state():
    world = World()
    name = opened(world)
    world.put_records(name, 1, [record(n, right=False) for n in range(1, 11)])
    world.trace.clear()
    state = world.auditor().look()
    assert (state["status"], state["alarm_seq"], state["mode_set_at"]) == ("alarm", 7, "2027-02-01T12:00:00Z")
    assert world.trace == ["escalate_all", "state"] and world.mode == "escalate_all"
    metric = json.loads(world.log[-1])
    assert metric["AuditCusum"] >= 6
    assert metric["_aws"]["CloudWatchMetrics"] == [
        {"Namespace": "RL/DS", "Dimensions": [[]], "Metrics": [{"Name": "AuditCusum", "Unit": "None"}]}]


def test_six_errors_do_not_alarm():
    world = World()
    name = opened(world)
    world.put_records(name, 1, [record(n, right=n > 6) for n in range(1, 11)])
    assert world.auditor().look()["alarm_seq"] is None
    assert world.mode == "certified" and json.loads(world.log[-1])["AuditCusum"] < 6


def test_a_crash_between_mode_and_state_is_repaired_by_the_next_run():
    world = World()
    name = opened(world)
    world.put_records(name, 1, [record(n, right=False) for n in range(1, 11)])
    world.crash_next_put = True
    with pytest.raises(RuntimeError):
        world.auditor().look()
    assert world.mode == "escalate_all" and len(world.states(name)) == 1
    assert world.auditor().look()["alarm_seq"] == 7 and world.mode == "escalate_all"


def test_the_loser_of_a_race_stops():
    world = World()
    name = opened(world)
    world.put_records(name, 1, [record(1)])
    world.lose_next_put = True
    assert world.auditor().run()["result"] == "another run is ahead"
    assert len(world.states(name)) == 1


def test_a_late_double_cannot_leave_the_mode_certified_after_the_alarm():
    world = World()
    name = opened(world)
    world.put_records(name, 1, [record(n, right=False) for n in range(1, 11)])
    world.auditor().look()
    world.mode = "certified"
    world.auditor().look()
    assert world.mode == "escalate_all"


def test_a_person_may_escalate_all_during_a_clean_stream():
    world = World()
    name = opened(world)
    world.mode = "escalate_all"
    world.put_records(name, 1, [record(1)])
    world.auditor().look()
    assert world.mode == "escalate_all"


def test_a_gap_waits_and_the_split_into_runs_does_not_change_the_result():
    records = [record(n, right=n % 3 != 0) for n in range(1, LENGTH + 1)]
    ends = []
    for size in (1, 7, LENGTH):
        world = World(page=3)
        name = opened(world)
        parts = [records[i:i + size] for i in range(0, LENGTH, size)]
        for number, part in enumerate(parts, 1):
            world.put_records(name, number, part)
            state = world.auditor().look()  # a new run each time: everything comes from the stored state
        assert state["status"] == "complete"
        ends.append({f: state[f] for f in ("alarm_seq", "prefix_sha256", "chart")})
    assert ends[0] == ends[1] == ends[2]

    world = World()
    name = opened(world)
    world.put_records(name, 2, records[10:20])
    assert world.auditor().look()["last_seq"] == 0
    world.put_records(name, 1, records[:10])
    assert world.auditor().look()["last_seq"] == 20


def test_a_record_changed_after_it_was_audited_makes_the_stream_invalid():
    world = World()
    name = opened(world)
    records = [record(n) for n in range(1, LENGTH + 1)]
    world.put_records(name, 1, records[:20])
    world.auditor().look()
    world.put_records(name, 1, [{**records[0], "score": 1.0}, *records[1:20]])
    world.put_records(name, 2, records[20:])
    state = world.auditor().look()
    assert (state["status"], state["reason"]) == ("invalid", "recount_mismatch")
    assert world.mode == "escalate_all"


def test_the_newest_stream_wins_also_over_midnight():
    before = datetime(2027, 2, 1, 23, 58, tzinfo=timezone.utc)
    world = World(now=before)
    opened(world)
    world.now = before + timedelta(minutes=4)
    second = run_id(world.now, OTHER)
    opened(world, second)
    assert world.auditor().newest()[0] == second


def test_one_run_follows_an_open_stream_within_its_time():
    world = World()
    name = opened(world)
    todo = [[record(n) for n in range(i, i + 10)] for i in range(1, LENGTH + 1, 10)]

    def next_batch():
        if todo:
            world.put_records(name, LENGTH // 10 - len(todo) + 1, todo.pop(0))

    world.on_sleep = next_batch
    result = world.auditor().run()
    assert result["result"] == "complete" and result["last_seq"] == LENGTH
    assert world.mono() <= handler.BUDGET_S and world.mode == "certified"


def test_a_stream_that_ended_long_ago_is_not_polled():
    world = World()
    name = opened(world)
    world.put_records(name, 1, [record(n) for n in range(1, LENGTH + 1)])
    world.auditor().look()
    world.now += handler.LINGER + timedelta(seconds=1)
    assert world.auditor().run()["looks"] == 1


def test_the_state_and_the_log_name_no_label_and_no_task():
    world = World()
    name = opened(world)
    world.put_records(name, 1, [record(n, right=False) for n in range(1, 11)])
    world.auditor().look()
    text = json.dumps(world.states(name)) + "".join(world.log)
    assert not any(word in text for word in ("queue_lag", "crash_loop", "label", "ambiguous", f"{3:016x}"))


def test_the_audit_reads_the_records_of_the_decision_function():
    from test_decide import RUN_ID, Aws, event, make

    aws = Aws()
    make(aws).handle(event(5, source="drill"))
    (key,) = aws.objects
    assert handler._KEY.fullmatch(key)[1] == RUN_ID
    truth = {n: {"task_id": f"{n - 1:016x}", "label_observed": "queue_lag", "ambiguous": False} for n in range(1, 6)}
    state = streams.advance(streams.open_state(RUN_ID, 5), aws.records(), truth)
    assert (state["status"], state["chart"]["wrong"]) == ("complete", 5)
