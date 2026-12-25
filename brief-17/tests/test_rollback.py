"""Every row of the decision table of step 9, with fakes in memory. Runs with pytest or plain python."""

import copy
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from b17_rollback.handler import Rollback, RollbackError  # noqa: E402

OLD, NEW = "a" * 64, "b" * 64
NOW = datetime(2027, 1, 12, 10, 10, tzinfo=timezone.utc)


class ClientError(Exception):
    def __init__(self, code):
        super().__init__(code)
        self.response = {"Error": {"Code": code}}


class FakeLambda:
    def __init__(self, version, weights=None):
        self.version, self.weights, self.revision = version, dict(weights or {}), 1
        self.updates = 0
        self.before_update = None

    def get_alias(self, FunctionName, Name):
        alias = {"FunctionVersion": self.version, "RevisionId": str(self.revision)}
        if self.weights:
            alias["RoutingConfig"] = {"AdditionalVersionWeights": dict(self.weights)}
        return alias

    def update_alias(self, FunctionName, Name, FunctionVersion, RoutingConfig, RevisionId):
        if self.before_update:
            hook, self.before_update = self.before_update, None
            hook()
        if RevisionId != str(self.revision):
            raise ClientError("PreconditionFailedException")
        self.version, self.weights = FunctionVersion, dict(RoutingConfig["AdditionalVersionWeights"])
        self.revision += 1
        self.updates += 1


class FakeTable:
    def __init__(self, item):
        self.item = item
        self.writes = 0
        self.fail = []  # errors for the next writes

    def get_item(self, TableName, Key, ConsistentRead):
        assert ConsistentRead and Key == {"model_id": {"S": "triage-clf"}, "item_id": {"S": "alias#live"}}
        if self.item is None:
            return {}
        return {"Item": {k: {"N": str(v)} if isinstance(v, int) else {"S": v} for k, v in self.item.items()}}

    def update_item(self, **call):
        if self.fail:
            raise self.fail.pop(0)
        values = call["ExpressionAttributeValues"]
        if values[":seen"]["N"] != str(self.item["revision"]):
            raise ClientError("ConditionalCheckFailedException")
        for placeholder, name in call["ExpressionAttributeNames"].items():
            kind, value = next(iter(values[":" + name].items()))
            self.item[name] = int(value) if kind == "N" else value
        self.writes += 1


def item(state, version="2", previous="1", **extra):
    artefacts = {"1": OLD, "2": NEW}
    return {
        "model_id": "triage-clf", "item_id": "alias#live", "state": state, "run_id": "b17-20270112T100000Z-1a2b3c4d",
        "version": version, "artefact_sha256": artefacts[version], "previous_version": previous,
        "previous_artefact_sha256": artefacts[previous], "updated_at": "2027-01-12T10:00:00Z", "revision": 5, **extra,
    }


def event(timestamp="2027-01-12T10:05:00.000+0000", value="ALARM", name="rl-ds-model-errors"):
    return {"time": "2027-01-12T10:05:00Z",
            "detail": {"alarmName": name, "state": {"value": value, "timestamp": timestamp}}}


def make(alias, table):
    lines = []
    rollback = Rollback(alias, table, function_name="rl-ds-model", alias="live", table="rl-ds-registry",
                        model_id="triage-clf", clock=lambda: NOW, log=lines.append)
    return rollback, lines


def run(alias, row, the_event=None):
    table = FakeTable(copy.deepcopy(row))
    rollback, lines = make(alias, table)
    return rollback.handle(the_event or event()), table, lines


def test_log_only_rows():
    cases = [
        (item("rolled_back"), event(), "already_rolled_back"),
        (None, event(), "no_item"),
        (item("live"), event("2027-01-12T09:59:59.000+0000"), "stale_event"),
        (item("live"), event(value="OK"), "not_alarm"),
    ]
    for row, the_event, reason in cases:
        alias = FakeLambda("2", {"3": 0.1})
        result, table, lines = run(alias, row, the_event)
        assert (result["rollback"], result["reason"]) == ("ignored", reason)
        assert alias.updates == 0 and table.writes == 0 and len(lines) == 1


def test_canary_with_weights():
    alias = FakeLambda("1", {"2": 0.1})
    result, table, lines = run(alias, item("canary", version="1", previous="1"))
    assert result["rollback"] == "weights_deleted" and alias.version == "1" and not alias.weights
    row = table.item
    assert (row["state"], row["version"], row["artefact_sha256"], row["revision"]) == ("rolled_back", "1", OLD, 6)
    assert row["alarm_at"] == "2027-01-12T10:05:00.000000Z" and row["rolled_back_at"] == "2027-01-12T10:10:00.000000Z"
    assert row["updated_at"] == row["rolled_back_at"] and row["run_id"].startswith("b17-")
    assert json.loads(lines[-1])["at"] == "2027-01-12T10:10:00.000000Z"


def test_live_without_weights_moves_back():
    alias = FakeLambda("2")
    result, table, _ = run(alias, item("live"))
    assert result["rollback"] == "moved_to_previous" and alias.version == "1"
    assert (table.item["version"], table.item["artefact_sha256"]) == ("1", OLD)


def test_live_without_a_previous_version_is_only_logged():
    alias = FakeLambda("1")
    row = item("live", version="1", previous="1", run_id="b17-20270112T100000Z-1a2b3c4d")
    row["previous_version"] = row["previous_artefact_sha256"] = None
    result, table, _ = run(alias, row)
    assert (result["rollback"], result["reason"]) == ("ignored", "no_previous")
    assert alias.updates == 0 and table.writes == 0


def test_live_already_on_previous_only_writes():
    alias = FakeLambda("1")
    result, table, _ = run(alias, item("live"))
    assert result["rollback"] == "already_on_previous" and alias.updates == 0
    assert (table.item["state"], table.item["version"], table.item["artefact_sha256"]) == ("rolled_back", "1", OLD)


def test_canary_without_weights_only_marks():
    alias = FakeLambda("1")
    result, table, _ = run(alias, item("canary", version="1", previous="1"))
    assert result["rollback"] == "marked_only" and alias.updates == 0
    assert (table.item["state"], table.item["version"]) == ("rolled_back", "1")


def with_data_from(start):
    late = event("2027-01-12T10:01:30.000+0000")
    late["detail"]["state"]["reasonData"] = json.dumps({"startDate": start, "period": 60})
    return late


def test_late_alarm_after_a_restore_keeps_the_previous_release():
    # Restored at 10:00:00; the minute of the failed canary is evaluated only afterwards.
    alias = FakeLambda("2")
    result, table, _ = run(alias, item("live"), with_data_from("2027-01-12T09:59:00.000+0000"))
    assert result["reason"] == "data_before_update" and alias.version == "2"
    assert alias.updates == 0 and table.writes == 0
    result, _, _ = run(alias, item("live"), with_data_from("2027-01-12T10:00:00.000+0000"))
    assert result["rollback"] == "moved_to_previous" and alias.version == "1"


def test_canary_alarm_with_older_data_still_removes_the_weight():
    alias = FakeLambda("1", {"2": 0.1})
    row = item("canary", version="1", previous="1")
    result, _, _ = run(alias, row, with_data_from("2027-01-12T09:59:00.000+0000"))
    assert result["rollback"] == "weights_deleted" and not alias.weights


def test_repeated_event_and_second_alarm_do_nothing():
    alias, table = FakeLambda("2"), FakeTable(item("live"))
    rollback, _ = make(alias, table)
    rollback.handle(event())
    later = event("2027-01-12T10:20:00.000+0000", name="rl-ds-model-duration")
    for again in (event(), later):
        assert rollback.handle(again)["reason"] == "already_rolled_back"
    assert alias.version == "1" and alias.updates == 1 and table.writes == 1


def test_two_concurrent_runs():
    alias, table = FakeLambda("2"), FakeTable(item("live"))
    first, _ = make(alias, table)
    second, lines = make(alias, table)
    alias.before_update = lambda: first.handle(event())  # the other run wins between read and move
    assert second.handle(event())["reason"] == "already_rolled_back"
    assert alias.version == "1" and alias.updates == 1 and table.writes == 1
    assert json.loads(lines[0])["rollback"] == "conflict"


def test_crash_between_move_and_write():
    alias, table = FakeLambda("2"), FakeTable(item("live"))
    table.fail = [RuntimeError("crash")]
    rollback, _ = make(alias, table)
    try:
        rollback.handle(event())
    except RuntimeError:
        pass
    else:
        raise AssertionError("the crash was swallowed")
    assert alias.version == "1" and table.item["state"] == "live"
    assert rollback.handle(event())["rollback"] == "already_on_previous"
    assert alias.updates == 1 and table.item["version"] == "1"


def test_alarm_between_item_write_and_move():
    # The job wrote the promotion (version 2, previous 1) and has not moved the alias yet.
    alias = FakeLambda("1", {"2": 0.1})
    job_revision = alias.get_alias("rl-ds-model", "live")["RevisionId"]
    result, table, _ = run(alias, item("live"))
    assert result["rollback"] == "weights_deleted" and alias.version == "1"
    assert (table.item["version"], table.item["artefact_sha256"]) == ("1", OLD)
    try:
        alias.update_alias("rl-ds-model", "live", "2", {"AdditionalVersionWeights": {}}, job_revision)
    except ClientError:
        pass
    else:
        raise AssertionError("the move of the job must be refused")


def test_item_conflict_reads_again():
    alias, table = FakeLambda("1", {"2": 0.1}), FakeTable(item("canary", version="1", previous="1"))
    table.fail = [ClientError("ConditionalCheckFailedException")]
    rollback, _ = make(alias, table)
    assert rollback.handle(event())["rollback"] == "marked_only"
    assert alias.updates == 1 and table.writes == 1


def test_three_conflicts_fail():
    alias, table = FakeLambda("1"), FakeTable(item("canary", version="1", previous="1"))
    table.fail = [ClientError("ConditionalCheckFailedException") for _ in range(4)]
    rollback, _ = make(alias, table)
    try:
        rollback.handle(event())
    except RollbackError:
        assert len(table.fail) == 1
    else:
        raise AssertionError("expected RollbackError")


if __name__ == "__main__":
    tests = [value for name, value in sorted(globals().items()) if name.startswith("test_")]
    for test in tests:
        test()
    print(f"{len(tests)} tests passed")
