"""The decision function: the decision table, the mode cache, idempotency and the shape of a record."""
import copy
import io
import json
import sys
from pathlib import Path

import jsonschema
import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from b18_decide import canon, handler  # noqa: E402
from b18_decide.core import decide, policy_problems  # noqa: E402

TASKSET, ARTEFACT, PLAN = "a" * 64, "b" * 64, "c" * 64
RUN_ID = "b18-20270201T235959Z-0123abcd"
POLICY = {
    "schema": "b18-policy/v1", "certified": True, "cutoff": 1.6, "x": 0.1, "delta": 0.05,
    "taskset_sha256": TASKSET, "artefact_sha256": ARTEFACT, "plan_sha256": PLAN, "rules_id": "rules-v1",
}


def task(i=0):
    return {
        "task_id": f"{i:016x}", "group_id": f"{i + 4096:016x}", "variant_no": 1, "split": "test",
        **{f"x_{n:02d}": 0.5 for n in range(1, 11)}, **{f"f_{n:02d}": -0.5 for n in range(1, 7)},
        "service": "api", "ts": "2027-01-04T08:15:00Z", "summary": "api: above baseline for 12 minutes",
    }


def row(arm, i=0, pred="crash_loop", p_max=0.81, **changes):
    is_model = arm == "model"
    return {
        "taskset_sha256": TASKSET, "task_id": f"{i:016x}", "split": "test", "arm": arm,
        "model_id": "triage-clf" if is_model else "rules-v1",
        "artefact_sha256": ARTEFACT if is_model else None, "config_hash": None, "trial_no": 1,
        "pred": pred, "p": None, "p_max": p_max if is_model else None,
        "run_id": "b17-20270112T101500Z-1a2b3c4d", **changes,
    }


def event(n=3, source="replay", batch_no=1, p_max=0.81):
    return {
        "run_id": RUN_ID, "batch_no": batch_no, "source": source,
        "items": [
            {"seq_no": i + 1, "task": task(i), "predictions": [row("model", i, p_max=p_max), row("rules", i)]}
            for i in range(n)
        ],
    }


class AwsError(Exception):
    def __init__(self, code, status):
        self.response = {"Error": {"Code": code}, "ResponseMetadata": {"HTTPStatusCode": status}}


class Clock:
    def __init__(self):
        self.now = 1_800_000_000.0

    def __call__(self):
        return self.now


class Aws:
    """S3, DynamoDB and SSM in memory, with the conditional writes the function relies on."""

    def __init__(self, mode="certified"):
        self.mode, self.version, self.reads = mode, 1, 0
        self.objects, self.items = {}, {}
        self.fail_put, self.fail_item = [], []

    def get_parameter(self, Name):
        assert Name == "/rl/ds/cascade/mode"
        self.reads += 1
        if isinstance(self.mode, Exception):
            raise self.mode
        return {"Parameter": {"Value": self.mode, "Version": self.version}}

    def put_object(self, Bucket, Key, Body, IfNoneMatch, ContentType):
        assert IfNoneMatch == "*"
        if self.fail_put:
            raise self.fail_put.pop(0)
        if Key in self.objects:
            raise AwsError("PreconditionFailed", 412)
        self.objects[Key] = Body

    def get_object(self, Bucket, Key):
        return {"Body": io.BytesIO(self.objects[Key])}

    def put_item(self, TableName, Item, ConditionExpression):
        assert ConditionExpression == "attribute_not_exists(task_id)"
        if self.fail_item:
            raise self.fail_item.pop(0)
        key = Item["run_id"]["S"], Item["task_id"]["S"]
        if key in self.items:
            raise AwsError("ConditionalCheckFailedException", 400)
        self.items[key] = Item

    def records(self):
        return [json.loads(line) for body in self.objects.values() for line in body.splitlines()]


def make(aws, policy=POLICY, clock=None, mono=None, log=lambda line: None):
    clock = clock or Clock()
    return handler.Decider(
        aws, aws, aws, "runs", "escalations", "/rl/ds/cascade/mode", policy, clock, mono or clock, log
    )


def reasons(answer):
    return [d["reason"] for d in answer["decisions"]]


# --- the decision table -----------------------------------------------------------------------------

DRAFT = {**POLICY, "certified": False, "cutoff": None}
UNCERTIFIED = {**POLICY, "certified": False}
GOOD = [row("model"), row("rules")]
TABLE = [
    ("policy_invalid", GOOD, None, "certified"),
    ("policy_invalid", GOOD, {**POLICY, "plan_sha256": None}, "certified"),
    ("policy_invalid", GOOD, {**POLICY, "cutoff": None}, "certified"),
    ("policy_invalid", GOOD, {**POLICY, "cutoff": True}, "certified"),
    ("policy_invalid", GOOD, {**POLICY, "certified": "true"}, "certified"),
    ("mode_unreadable", GOOD, POLICY, None),
    ("mode_escalate_all", GOOD, POLICY, "escalate_all"),
    ("mode_invalid", GOOD, POLICY, ""),
    ("mode_invalid", GOOD, POLICY, "true"),
    ("mode_invalid", GOOD, POLICY, "Certified"),
    ("mode_invalid", GOOD, POLICY, "certified "),
    ("nothing_certified", GOOD, DRAFT, "certified"),
    ("model_prediction_missing", [row("rules")], POLICY, "certified"),
    ("rules_prediction_missing", [row("model")], POLICY, "certified"),
    ("prediction_inconsistent", GOOD + [row("model", p_max=0.99)], POLICY, "certified"),
    ("prediction_inconsistent", [row("model", trial_no=2), row("rules")], POLICY, "certified"),
    ("prediction_inconsistent", [row("model", 7), row("rules")], POLICY, "certified"),
    ("model_digest_mismatch", [row("model", artefact_sha256="d" * 64), row("rules")], POLICY, "certified"),
    ("model_digest_mismatch", [row("model", artefact_sha256=None), row("rules")], POLICY, "certified"),
    ("taskset_mismatch", [row("model"), row("rules", taskset_sha256="d" * 64)], POLICY, "certified"),
    ("rules_mismatch", [row("model"), row("rules", model_id="rules-v2")], POLICY, "certified"),
    ("model_abstained", [row("model", pred="abstain"), row("rules", pred="abstain")], POLICY, "certified"),
    ("score_invalid", [row("model", p_max=None), row("rules")], POLICY, "certified"),
    ("score_invalid", [row("model", p_max=float("nan")), row("rules")], POLICY, "certified"),
    ("score_invalid", [row("model", p_max=1.01), row("rules")], POLICY, "certified"),
    ("score_below_cutoff", [row("model"), row("rules", pred="queue_lag")], POLICY, "certified"),
    ("score_below_cutoff", [row("model"), row("rules", pred="abstain")], POLICY, "certified"),
]


@pytest.mark.parametrize("reason,rows,policy,mode", TABLE)
def test_every_other_case_escalates_with_its_reason(reason, rows, policy, mode):
    made = decide(task(), rows, policy, mode)
    assert (made["decision"], made["reason"]) == ("escalate", reason)
    assert made["answer"] is None and made["certified"] is False


def test_a_valid_request_is_automated():
    made = decide(task(), GOOD + [row("majority", pred="cpu_saturation")], POLICY, "certified")
    assert (made["decision"], made["answer"], made["reason"]) == ("automate", "crash_loop", "score_passed")
    assert made["score"] == 1.81 and made["certified"] is True
    assert made["policy_sha256"] == canon.sha256_obj(POLICY)
    assert (made["plan_sha256"], made["taskset_sha256"], made["artefact_sha256"]) == (PLAN, TASKSET, ARTEFACT)


@pytest.mark.parametrize("p_max,decision", [(0.6, "automate"), (0.599999, "escalate")])
def test_the_cutoff_itself_passes(p_max, decision):
    assert decide(task(), [row("model", p_max=p_max), row("rules")], POLICY, "certified")["decision"] == decision


def test_the_mode_wins_over_a_changed_digest():
    rows = [row("model", artefact_sha256="d" * 64), row("rules")]
    assert decide(task(), rows, POLICY, "escalate_all")["reason"] == "mode_escalate_all"
    made = decide(task(), rows, POLICY, "certified")
    assert made["reason"] == "model_digest_mismatch"
    assert (made["artefact_sha256"], made["policy_artefact_sha256"]) == ("d" * 64, ARTEFACT)


def test_the_uncertified_policy_automates_in_the_drill_only():
    drill = make(Aws(), UNCERTIFIED).handle(event(1, "drill"))["decisions"][0]
    assert (drill["decision"], drill["reason"]) == ("automate", "score_passed_uncertified")
    assert drill["certified"] is False
    assert reasons(make(Aws(), UNCERTIFIED).handle(event(1, "replay"))) == ["nothing_certified"]


# --- hashes and the policy file -----------------------------------------------------------------------

def test_the_policy_hash_ignores_layout_and_sees_values(tmp_path):
    shuffled = tmp_path / "policy.json"
    shuffled.write_bytes(json.dumps(dict(reversed(POLICY.items())), indent=4).replace("\n", "\r\n").encode())
    assert canon.sha256_obj(handler.load_policy(shuffled)) == canon.sha256_obj(POLICY)
    assert canon.sha256_obj({**POLICY, "cutoff": 1.600001}) != canon.sha256_obj(POLICY)
    assert canon.canonical_bytes({"b": 0.10, "a": "é"}) == '{"a":"é","b":0.1}\n'.encode()
    with pytest.raises(ValueError):
        canon.canonical_bytes({"a": float("nan")})


def test_the_plan_hash_has_the_form_of_brief_16():
    assert canon.plan_canonical_bytes({"b": [1, 2], "a": "x"}) == b"a: x\nb:\n- 1\n- 2\n"


def test_the_committed_policy_follows_its_schema_and_never_automates_unless_certified():
    schema = json.loads((ROOT / "policy/policy-v1.schema.json").read_text(encoding="utf-8"))
    policy = handler.load_policy()
    jsonschema.validate(policy, schema)
    if policy["cutoff"] is None:
        assert decide(task(), GOOD, policy, "certified")["decision"] == "escalate"
    else:
        assert policy_problems(policy) == []
    for broken in ({**POLICY, "cutoff": None}, {**POLICY, "plan_sha256": None}):
        with pytest.raises(jsonschema.ValidationError):
            jsonschema.validate(broken, schema)


def test_a_missing_or_broken_policy_escalates_without_a_record(tmp_path):
    (tmp_path / "broken.json").write_text("{", encoding="utf-8")
    for path in (tmp_path / "none.json", tmp_path / "broken.json"):
        aws = Aws()
        assert reasons(make(aws, handler.load_policy(path)).handle(event())) == ["policy_invalid"] * 3
        assert not aws.objects and not aws.items


# --- the mode cache -------------------------------------------------------------------------------------

def test_the_cache_ends_at_ten_seconds():
    aws, clock = Aws(), Clock()
    decider = make(aws, clock=clock)
    decider.handle(event(3, batch_no=1))
    assert aws.reads == 1
    aws.mode = "escalate_all"
    clock.now += 9.999
    assert reasons(decider.handle(event(1, batch_no=2))) == ["score_passed"] and aws.reads == 1
    clock.now += 0.001
    assert reasons(decider.handle(event(1, batch_no=3))) == ["mode_escalate_all"] and aws.reads == 2


@pytest.mark.parametrize("wall_step,mono_step", [(60, 0), (0, 60), (-1, 1)])
def test_either_clock_ends_the_cache(wall_step, mono_step):
    aws, wall, mono = Aws(), Clock(), Clock()
    reader = handler.ModeReader(aws, "/rl/ds/cascade/mode", wall, mono)
    reader.read()
    wall.now, mono.now = wall.now + wall_step, mono.now + mono_step
    reader.read()
    assert aws.reads == 2


@pytest.mark.parametrize("error", [AwsError("AccessDeniedException", 400), TimeoutError()])
def test_a_failed_refresh_never_uses_the_old_value(error):
    aws, clock = Aws(), Clock()
    decider = make(aws, clock=clock)
    assert reasons(decider.handle(event(1))) == ["score_passed"]
    clock.now += 10
    aws.mode = error
    assert reasons(decider.handle(event(5, batch_no=2))) == ["mode_unreadable"] * 5
    assert aws.reads == 2  # one failure per batch
    aws.mode = "certified"
    assert reasons(decider.handle(event(1, batch_no=3))) == ["score_passed"]  # a failure is not cached


def test_the_mode_can_change_inside_a_batch():
    aws, clock = Aws(), Clock()

    class SlowClock:
        def __call__(self):  # every look at the clock costs one second
            clock.now += 1
            return clock.now

    decider = make(aws, clock=SlowClock(), mono=clock)
    original = aws.get_parameter

    def once_certified(Name):
        found = original(Name)
        aws.mode, aws.version = "escalate_all", 2
        return found

    aws.get_parameter = once_certified
    made = reasons(decider.handle(event(20)))
    switch = made.index("mode_escalate_all")
    assert 0 < switch < 20
    assert made == ["score_passed"] * switch + ["mode_escalate_all"] * (20 - switch)
    assert [r["mode_version"] for r in aws.records()] == [1] * switch + [2] * (20 - switch)


# --- records, the queue and repeats -----------------------------------------------------------------------

def test_records_follow_the_schema_and_carry_the_hashes():
    schema = json.loads((ROOT / "policy/decision-record-v1.schema.json").read_text(encoding="utf-8"))
    aws = Aws()
    batch = event(3)
    batch["items"][1]["predictions"][0]["p_max"] = 0.2
    make(aws).handle(batch)
    assert list(aws.objects) == [f"decisions/dt=2027-02-01/{RUN_ID}-0001.ndjson"]
    records = aws.records()
    assert [r["decision"] for r in records] == ["automate", "escalate", "automate"]
    for record in records:
        jsonschema.validate(record, schema)
        assert all(record[f] for f in ("policy_sha256", "plan_sha256", "taskset_sha256", "artefact_sha256"))
        for field in ("plan_sha256", "policy_sha256"):
            with pytest.raises(jsonschema.ValidationError):
                jsonschema.validate({k: v for k, v in record.items() if k != field}, schema)
    (item,) = aws.items.values()
    assert item["reason"] == {"S": "score_below_cutoff"} and item["score"] == {"N": "1.2"}
    assert item["model_pred"] == {"S": "crash_loop"} and item["status"] == {"S": "open"}


def test_a_repeat_returns_the_first_decisions():
    aws, clock = Aws(), Clock()
    decider = make(aws, clock=clock)
    first = decider.handle(event())
    aws.mode = "escalate_all"
    clock.now += 86_400
    second = decider.handle(event())
    assert second["repeated"] is True and second["decisions"] == first["decisions"]
    assert len(aws.objects) == 1 and not aws.items


def test_another_request_under_the_same_number_is_refused():
    aws = Aws()
    decider = make(aws)
    decider.handle(event())
    before = copy.deepcopy(aws.objects)
    with pytest.raises(handler.IdempotencyConflict):
        decider.handle(event(p_max=0.82))
    assert aws.objects == before


def test_a_repeat_fills_the_queue_after_a_crash():
    aws = Aws("escalate_all")
    decider = make(aws)
    aws.fail_item = [AwsError("ProvisionedThroughputExceededException", 400)]
    with pytest.raises(AwsError):
        decider.handle(event())
    assert len(aws.objects) == 1 and not aws.items
    decider.handle(event())
    decider.handle(event())
    assert len(aws.items) == 3


def test_no_record_means_no_answer():
    aws = Aws()
    aws.fail_put = [AwsError("AccessDenied", 403)]
    with pytest.raises(AwsError):
        make(aws).handle(event())
    assert not aws.objects


def test_a_write_conflict_is_tried_again_but_not_for_ever():
    aws = Aws()
    aws.fail_put = [AwsError("ConditionalRequestConflict", 409)] * 2
    assert make(aws).handle(event())["repeated"] is False
    aws = Aws()
    aws.fail_put = [AwsError("ConditionalRequestConflict", 409)] * 3
    with pytest.raises(AwsError):
        make(aws).handle(event())


# --- the shape of the event ----------------------------------------------------------------------------------

def _set(path, value):
    def change(e):
        for step in path[:-1]:
            e = e[step]
        e[path[-1]] = value
    return change


BAD_EVENTS = {
    "run_id form": _set(["run_id"], "drill-1"),
    "run_id date": _set(["run_id"], "b18-20271301T000000Z-0123abcd"),
    "batch_no zero": _set(["batch_no"], 0),
    "batch_no boolean": _set(["batch_no"], True),
    "source": _set(["source"], "control"),
    "no items": _set(["items"], []),
    "too many items": lambda e: e["items"].extend(event(51)["items"]),
    "repeated task": lambda e: e["items"].append(copy.deepcopy(e["items"][0])),
    "llm arm": _set(["items", 0, "predictions", 0, "arm"], "llm"),
    "text score": _set(["items", 0, "predictions", 0, "p_max"], "0.9"),
    "nested p": _set(["items", 0, "predictions", 0, "p"], [{"a": 1}]),
    "NaN": _set(["items", 0, "predictions", 0, "p_max"], float("nan")),
    "missing field": lambda e: e["items"][0]["task"].pop("service"),
}


@pytest.mark.parametrize("name", BAD_EVENTS)
def test_a_malformed_event_is_refused_without_a_trace(name):
    aws, bad = Aws(), event()
    BAD_EVENTS[name](bad)
    with pytest.raises(handler.InputInvalid):
        make(aws).handle(bad)
    assert not aws.objects and not aws.items


def test_the_largest_batch_is_accepted():
    assert len(make(Aws()).handle(event(handler.MAX_ITEMS))["decisions"]) == 50
