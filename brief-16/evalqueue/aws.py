"""AWS backend. The only file that imports boto3, and only when a client is needed."""

from __future__ import annotations

import os

from .base import (
    CONNECT_TIMEOUT_S,
    LEASE_ID,
    READ_TIMEOUT_S,
    REGION,
    BackendError,
    CapReached,
    ModelCallError,
    ObjectExists,
    Refused,
    RunSettings,
    SystemClock,
    parse_utc,
)
from .lease import LeaseClient

LOCKS_TABLE, LOCKS_KEY = "rl-ds-locks", "lock_id"
BUDGET_TABLE, BUDGET_KEY = "rl-ds-budget", "budget_id"
RPM_PARAMETER = "/rl/ds/bedrock/rpm_cap"
# These answers can repeat a part of the request, so only their code is shown.
QUIET_CODES = {"ValidationException", "ModelErrorException"}


def make_client(service: str):
    """Client in the one Region. For the model every automatic repeat is off: a repeat must be a counted call."""
    import boto3
    from botocore.config import Config

    retries = {"total_max_attempts": 1} if service == "bedrock-runtime" else {"mode": "standard", "max_attempts": 4}
    config = Config(connect_timeout=CONNECT_TIMEOUT_S, read_timeout=READ_TIMEOUT_S, retries=retries)
    return boto3.client(service, region_name=REGION, config=config)


def error_code(error: Exception) -> str:
    response = getattr(error, "response", None) or {}
    return str(response.get("Error", {}).get("Code") or type(error).__name__)


def describe(what: str, error: Exception) -> str:
    code = error_code(error)
    message = (getattr(error, "response", None) or {}).get("Error", {}).get("Message", "")
    return f"{what}: {code}" + (f": {message[:300]}" if message and code not in QUIET_CODES else "")


class DynamoLeaseStore:
    def __init__(self, client):
        self.client = client
        self.key = {LOCKS_KEY: {"S": LEASE_ID}}

    def _write(self, operation: str, **request) -> bool:
        try:
            getattr(self.client, operation)(TableName=LOCKS_TABLE, Key=self.key, **request)
            return True
        except Exception as error:
            if error_code(error) == "ConditionalCheckFailedException":
                return False
            raise BackendError(describe("lease", error)) from None

    def take(self, holder: str, now: int, expires_at: int) -> bool:
        return self._write(
            "update_item",
            UpdateExpression="SET holder = :me, expires_at = :end",
            # The holder may take it again: a repeated request after a lost answer.
            ConditionExpression=f"attribute_not_exists({LOCKS_KEY}) OR expires_at < :now OR holder = :me",
            ExpressionAttributeValues={
                ":me": {"S": holder},
                ":end": {"N": str(expires_at)},
                ":now": {"N": str(now)},
            },
        )

    def renew(self, holder: str, expires_at: int) -> bool:
        return self._write(
            "update_item",
            UpdateExpression="SET expires_at = :end",
            ConditionExpression="holder = :me",
            ExpressionAttributeValues={":me": {"S": holder}, ":end": {"N": str(expires_at)}},
        )

    def release(self, holder: str) -> bool:
        return self._write(
            "delete_item",
            ConditionExpression="holder = :me",
            ExpressionAttributeValues={":me": {"S": holder}},
        )

    def read(self):
        try:
            item = self.client.get_item(TableName=LOCKS_TABLE, Key=self.key, ConsistentRead=True).get("Item")
        except Exception as error:
            raise BackendError(describe("lease", error)) from None
        return (item["holder"]["S"], int(item["expires_at"]["N"])) if item else None


def read_rpm_cap(client) -> int:
    """The parameter must be readable and an integer; RunSettings checks the range."""
    try:
        return int(client.get_parameter(Name=RPM_PARAMETER)["Parameter"]["Value"])
    except ValueError:
        raise BackendError("rpm_cap is not an integer") from None
    except Exception as error:
        raise BackendError(describe("rpm_cap", error)) from None


class AwsBackend:
    def __init__(self, settings: RunSettings, bucket: str, client=make_client, clock=None):
        self.settings, self.bucket = settings, bucket
        self.clock = clock or SystemClock()
        self.s3, self.dynamodb, self.bedrock = client("s3"), client("dynamodb"), client("bedrock-runtime")
        self.lease = LeaseClient(DynamoLeaseStore(self.dynamodb), settings.holder, self.clock)
        self.budget_key = {BUDGET_KEY: {"S": f"brief-{settings.brief}"}}

    @classmethod
    def from_env(cls, environ=None, client=make_client):
        environ = os.environ if environ is None else environ
        names = ("RUN_ID", "BRIEF", "HOLDER", "CALL_CAP", "RUNS_BUCKET", "RUNS_PREFIX", "DEADLINE", "RPM_CAP")
        values = {name: environ.get(f"EVALQ_{name}", "") for name in names}
        missing = [f"EVALQ_{name}" for name, value in values.items() if not value]
        if missing:
            raise Refused(f"not set: {', '.join(missing)}. Live calls run only in evals-live.yml")
        if not values["CALL_CAP"].isdigit() or not values["RPM_CAP"].isdigit():
            raise Refused("EVALQ_CALL_CAP and EVALQ_RPM_CAP must be integers")
        settings = RunSettings(
            run_id=values["RUN_ID"],
            holder=values["HOLDER"],
            call_cap=int(values["CALL_CAP"]),
            deadline=parse_utc(values["DEADLINE"]),
            rpm_cap=int(values["RPM_CAP"]),
        )
        if values["BRIEF"] != str(settings.brief) or values["RUNS_PREFIX"] != settings.prefix:
            raise Refused("EVALQ_BRIEF and EVALQ_RUNS_PREFIX must belong to EVALQ_RUN_ID")
        return cls(settings, values["RUNS_BUCKET"], client)

    # Lease, budget, model

    def lease_seconds_left(self) -> int:
        return self.lease.seconds_left()

    def calls_used(self) -> int:
        try:
            item = self.dynamodb.get_item(TableName=BUDGET_TABLE, Key=self.budget_key, ConsistentRead=True).get("Item")
        except Exception as error:
            raise BackendError(describe("budget", error)) from None
        return int(item["calls"]["N"]) if item and "calls" in item else 0

    def count_call(self) -> None:
        """Add one call if the brief stays within its cap. Runs before the call is sent."""
        if self.settings.call_cap < 1:
            raise CapReached("the cap of this brief is 0 calls")
        try:
            self.dynamodb.update_item(
                TableName=BUDGET_TABLE,
                Key=self.budget_key,
                UpdateExpression="ADD calls :one",
                ConditionExpression="attribute_not_exists(calls) OR calls < :cap",
                ExpressionAttributeValues={":one": {"N": "1"}, ":cap": {"N": str(self.settings.call_cap)}},
            )
        except Exception as error:
            if error_code(error) == "ConditionalCheckFailedException":
                raise CapReached(f"the cap of {self.settings.call_cap} calls is used up") from None
            raise BackendError(describe("budget", error)) from None

    def converse(self, **request) -> dict:
        try:
            return self.bedrock.converse(**request)
        except Exception as error:
            raise ModelCallError(describe("model call", error)) from None

    # Objects below runs/brief-NN/<run_id>/

    def put_once(self, name: str, body: bytes) -> None:
        try:
            self.s3.put_object(
                Bucket=self.bucket,
                Key=self.settings.prefix + name,
                Body=body,
                IfNoneMatch="*",
                ContentType="application/json" if name.endswith(".json") else "application/x-ndjson",
            )
        except Exception as error:
            if error_code(error) in ("PreconditionFailed", "ConditionalRequestConflict", "412", "409"):
                raise ObjectExists("the object exists already") from None
            raise BackendError(describe("write of a result", error)) from None

    def get(self, name: str) -> bytes | None:
        try:
            return self.s3.get_object(Bucket=self.bucket, Key=self.settings.prefix + name)["Body"].read()
        except Exception as error:
            code = error_code(error)
            # The role may list only with a prefix below runs/, and GetObject sends no prefix, so S3 can answer
            # AccessDenied for a key that does not exist. A listing, which sends one, tells the two apart.
            if code in ("NoSuchKey", "404") or (code == "AccessDenied" and name not in self.list_names(name)):
                return None
            raise BackendError(describe("read of a result", error)) from None

    def list_names(self, prefix: str) -> list[str]:
        full = self.settings.prefix + prefix
        names, token = [], {}
        try:
            while True:
                page = self.s3.list_objects_v2(Bucket=self.bucket, Prefix=full, **token)
                names += [item["Key"][len(self.settings.prefix) :] for item in page.get("Contents", [])]
                if not page.get("IsTruncated"):
                    return sorted(names)
                token = {"ContinuationToken": page["NextContinuationToken"]}
        except Exception as error:
            raise BackendError(describe("list of results", error)) from None

