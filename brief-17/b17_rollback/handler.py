"""On ALARM of a model alarm, take the canary or the new version off the alias.

The decision table of brief-17/PLAN.md, step 9; the first row that matches wins:

    state is rolled_back, no item, or the event is older than updated_at  -> log only
    the alias has weights                                                -> delete them
    no weights, state live                                               -> alias to previous_version
        (log only when the move would follow an alarm whose data began before updated_at)
    no weights, state canary                                             -> only write rolled_back

The alias changes with its RevisionId and the item on its revision. After a conflict both are read again.
"""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone

ATTEMPTS = 3
SORT_KEY = "item_id"  # brief-16/infra/16-base/tables.tf
CONFLICTS = {"PreconditionFailedException", "ResourceConflictException", "ConditionalCheckFailedException"}


class RollbackError(Exception):
    """The alarm could not be handled. The invocation fails, so that it is seen and retried."""


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def stamp(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def parse_time(text: str) -> datetime:
    moment = datetime.fromisoformat(text.replace("Z", "+00:00"))
    return moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)


def data_start(state: dict) -> datetime | None:
    """Start of the oldest datapoint behind the alarm; None when the event does not say (set-alarm-state)."""
    try:
        return parse_time(json.loads(state["reasonData"])["startDate"])
    except (KeyError, TypeError, ValueError, AttributeError):
        return None


def is_conflict(error: Exception) -> bool:
    return getattr(error, "response", {}).get("Error", {}).get("Code") in CONFLICTS


def plain(attribute: dict):
    """One DynamoDB attribute value. The item holds strings, numbers and nulls only."""
    if "S" in attribute:
        return attribute["S"]
    if "N" in attribute:
        return int(attribute["N"])
    return None


class Rollback:
    def __init__(self, lambda_client, dynamodb, *, function_name, alias, table, model_id, clock=utc_now, log=print):
        self.lambda_client = lambda_client
        self.dynamodb = dynamodb
        self.function_name = function_name
        self.alias = alias
        self.table = table
        self.model_id = model_id
        self.clock = clock
        self.log = log

    def key(self) -> dict:
        return {"model_id": {"S": self.model_id}, SORT_KEY: {"S": f"alias#{self.alias}"}}

    def read_item(self) -> dict | None:
        found = self.dynamodb.get_item(TableName=self.table, Key=self.key(), ConsistentRead=True).get("Item")
        return None if found is None else {name: plain(value) for name, value in found.items()}

    def handle(self, event: dict) -> dict:
        detail = event.get("detail", {})
        state = detail.get("state", {})
        if state.get("value") != "ALARM":
            return self.report("ignored", detail, reason="not_alarm")
        alarm_at = parse_time(state.get("timestamp") or event["time"])
        for attempt in range(1, ATTEMPTS + 1):
            try:
                return self.decide(detail, alarm_at)
            except Exception as error:
                if not is_conflict(error):
                    raise
                self.log(json.dumps({"rollback": "conflict", "attempt": attempt, "at": stamp(self.clock())}))
        raise RollbackError(f"still a conflict after {ATTEMPTS} attempts")

    def decide(self, detail: dict, alarm_at: datetime) -> dict:
        alias = self.lambda_client.get_alias(FunctionName=self.function_name, Name=self.alias)
        item = self.read_item()
        if item is None:
            return self.report("ignored", detail, reason="no_item")
        if item["state"] == "rolled_back":
            return self.report("ignored", detail, reason="already_rolled_back")
        if alarm_at < parse_time(item["updated_at"]):
            return self.report("ignored", detail, reason="stale_event")
        if item["state"] not in ("canary", "live"):
            raise RollbackError(f"unknown state {item['state']!r}")

        version = alias["FunctionVersion"]
        if (alias.get("RoutingConfig") or {}).get("AdditionalVersionWeights"):
            action = "weights_deleted"
            self.update_alias(alias, version)
        elif item["state"] == "live":
            target = item.get("previous_version")
            if not target:
                # The demo leaves the first version live: there is nothing to go back to.
                return self.report("ignored", detail, reason="no_previous")
            action = "already_on_previous" if version == target else "moved_to_previous"
            if version != target:
                # A restore writes the item while the minute of the bad canary is still unevaluated: its
                # alarm is newer than updated_at but says nothing about the version that is live now.
                since = data_start(detail["state"])
                if since is not None and since < parse_time(item["updated_at"]):
                    return self.report("ignored", detail, reason="data_before_update")
                self.update_alias(alias, target)
            version = target
        else:
            action = "marked_only"

        moved_at = self.clock()
        self.write_item(item, version, alarm_at, moved_at)
        return self.report(action, detail, version=version, alarm_at=stamp(alarm_at), rolled_back_at=stamp(moved_at))

    def update_alias(self, alias: dict, version: str) -> None:
        self.lambda_client.update_alias(
            FunctionName=self.function_name,
            Name=self.alias,
            FunctionVersion=version,
            RoutingConfig={"AdditionalVersionWeights": {}},
            RevisionId=alias["RevisionId"],
        )

    def write_item(self, item: dict, version: str, alarm_at: datetime, moved_at: datetime) -> None:
        """version and artefact_sha256 name what the alias really points to."""
        if version == item.get("version"):
            artefact = item["artefact_sha256"]
        elif version == item.get("previous_version"):
            artefact = item["previous_artefact_sha256"]
        else:
            raise RollbackError("the alias points to a version that the item does not name")
        fields = {
            "state": {"S": "rolled_back"},
            "version": {"S": version},
            "artefact_sha256": {"S": artefact},
            "alarm_at": {"S": stamp(alarm_at)},
            "rolled_back_at": {"S": stamp(moved_at)},
            "updated_at": {"S": stamp(moved_at)},
            "revision": {"N": str(item["revision"] + 1)},
        }
        values = {f":{name}": value for name, value in fields.items()}
        values[":seen"] = {"N": str(item["revision"])}
        self.dynamodb.update_item(
            TableName=self.table,
            Key=self.key(),
            UpdateExpression="SET " + ", ".join(f"#{name} = :{name}" for name in fields),
            ConditionExpression="#revision = :seen",
            ExpressionAttributeNames={f"#{name}": name for name in fields},
            ExpressionAttributeValues=values,
        )

    def report(self, action: str, detail: dict, **extra) -> dict:
        line = {"rollback": action, "alarm": detail.get("alarmName"), "at": stamp(self.clock()), **extra}
        self.log(json.dumps(line, sort_keys=True))
        return line


_rollback: Rollback | None = None


def handler(event, context):
    global _rollback
    if _rollback is None:
        import boto3  # lazy: the offline tests run without it

        _rollback = Rollback(
            boto3.client("lambda"),
            boto3.client("dynamodb"),
            function_name=os.environ["MODEL_FUNCTION_NAME"],
            alias=os.environ["MODEL_ALIAS"],
            table=os.environ["REGISTRY_TABLE"],
            model_id=os.environ["MODEL_ID"],
        )
    return _rollback.handle(event)
