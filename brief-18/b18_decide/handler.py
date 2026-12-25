"""Lambda rl-ds-decide: a batch of tasks in, one decision per task out.

Event: run_id (one per stream), batch_no, source ("replay" or "drill") and items, each with seq_no,
task (a task line) and predictions (predictions-v1 lines). The shape is closed: an unknown field is
refused, so a label cannot come in by mistake.

The record in S3 is written before the answer leaves. A repeated batch gets the first decisions back,
also when the mode has changed since. Every error means "escalate" for the caller.
"""
import json
import os
import re
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from .canon import canonical_bytes, sha256_obj
from .core import MODES, decide, policy_problems

POLICY_PATH = Path(__file__).resolve().parents[1] / "policy" / "policy-v1.json"
CACHE_SECONDS = 10.0
MAX_ITEMS = 50
SOURCES = ("replay", "drill")
ARMS = ("majority", "rules", "model")

_RUN_ID = re.compile(r"b18-(\d{8}T\d{6}Z)-[0-9a-f]{8}", re.ASCII)
_ID = re.compile(r"[0-9a-f]{16}")
_NUM, _INT, _STR = (int, float), (int,), (str,)
_NONE = (type(None),)
TASK_FIELDS = {
    "task_id": _STR, "group_id": _STR, "variant_no": _INT, "split": _STR,
    **{f"x_{i:02d}": _NUM for i in range(1, 11)},
    **{f"f_{i:02d}": _NUM for i in range(1, 7)},
    "service": _STR, "ts": _STR, "summary": _STR,
}
PREDICTION_FIELDS = {
    "taskset_sha256": _STR, "task_id": _STR, "split": _STR, "arm": _STR, "model_id": _STR,
    "artefact_sha256": _STR + _NONE, "config_hash": _STR + _NONE, "trial_no": _INT, "pred": _STR,
    "p": (list,) + _NONE, "p_max": _NUM + _NONE, "run_id": _STR,
}
OUTPUT_FIELDS = (
    "run_id", "task_id", "decision", "answer", "score", "reason", "certified", "policy_sha256",
)
QUEUE_FIELDS = (
    "run_id", "task_id", "reason", "source", "score", "seq_no", "policy_sha256", "artefact_sha256",
)


class InputInvalid(ValueError):
    """The message names the place in the event, never a value or an unknown field name."""


class IdempotencyConflict(RuntimeError):
    pass


def _fail(where):
    raise InputInvalid(f"input_invalid: {where}")


def _shape(obj, fields, where):
    if not isinstance(obj, dict) or set(obj) != set(fields):
        _fail(where)
    for name, types in fields.items():
        if not isinstance(obj[name], types) or isinstance(obj[name], bool):
            _fail(f"{where}.{name}")


def check_event(event) -> None:
    _shape(event, {"run_id": _STR, "batch_no": _INT, "source": _STR, "items": (list,)}, "event")
    match = _RUN_ID.fullmatch(event["run_id"])
    if not match:
        _fail("run_id")
    try:
        datetime.strptime(match[1], "%Y%m%dT%H%M%SZ")
    except ValueError:
        _fail("run_id")
    if not 1 <= event["batch_no"] <= 9999:
        _fail("batch_no")
    if event["source"] not in SOURCES:
        _fail("source")
    if not 1 <= len(event["items"]) <= MAX_ITEMS:
        _fail("items")
    seen = set()
    for i, item in enumerate(event["items"]):
        where = f"items[{i}]"
        _shape(item, {"seq_no": _INT, "task": (dict,), "predictions": (list,)}, where)
        if item["seq_no"] < 1:
            _fail(f"{where}.seq_no")
        _shape(item["task"], TASK_FIELDS, f"{where}.task")
        task_id = item["task"]["task_id"]
        if not _ID.fullmatch(task_id) or task_id in seen:
            _fail(f"{where}.task.task_id")
        seen.add(task_id)
        for j, row in enumerate(item["predictions"]):
            _shape(row, PREDICTION_FIELDS, f"{where}.predictions[{j}]")
            if row["arm"] not in ARMS:
                _fail(f"{where}.predictions[{j}].arm")
            if row["p"] is not None and not all(
                isinstance(v, (int, float)) and not isinstance(v, bool) for v in row["p"]
            ):
                _fail(f"{where}.predictions[{j}].p")
    try:
        canonical_bytes(event)
    except ValueError:  # NaN or infinity
        _fail("event")


class ModeReader:
    """The mode parameter with a cache of less than 10 seconds.

    The age counts from before the request was sent and is the larger of two clocks, because the
    monotonic clock may stand still while Lambda freezes the environment. A failed refresh never
    falls back to the old value, and a failure is not cached.
    """

    def __init__(self, ssm, name, wall=time.time, mono=time.monotonic):
        self._ssm, self._name, self._wall, self._mono = ssm, name, wall, mono
        self._cached = None  # value, version, wall time, monotonic time

    def _age(self) -> float:
        wall, mono = self._wall() - self._cached[2], self._mono() - self._cached[3]
        return float("inf") if min(wall, mono) < 0 else max(wall, mono)

    def read(self):
        """Returns (value, version, age in ms); (None, None, None) when it cannot be read."""
        age = float("inf") if self._cached is None else self._age()
        if age >= CACHE_SECONDS:
            self._cached = None
            started = self._wall(), self._mono()
            try:
                found = self._ssm.get_parameter(Name=self._name)["Parameter"]
                self._cached = (found["Value"], found.get("Version"), *started)
            except Exception:  # denied, missing, timeout, malformed: all mean "unreadable"
                return None, None, None
            age = 0.0
        return self._cached[0], self._cached[1], round(age * 1000)


def load_policy(path=POLICY_PATH):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def record_key(run_id, batch_no) -> str:
    day = f"{run_id[4:8]}-{run_id[8:10]}-{run_id[10:12]}"  # from run_id, so a retry keeps the key
    return f"decisions/dt={day}/{run_id}-{batch_no:04d}.ndjson"


def _mode_name(value) -> str:
    return "unreadable" if value is None else value if value in MODES else "invalid"


def _error(exc):
    response = getattr(exc, "response", None) or {}
    code = str(response.get("Error", {}).get("Code", ""))
    return code, response.get("ResponseMetadata", {}).get("HTTPStatusCode")


class Decider:
    def __init__(self, s3, dynamodb, ssm, bucket, table, parameter, policy,
                 wall=time.time, mono=time.monotonic, log=print):
        self._s3, self._dynamodb, self._bucket, self._table = s3, dynamodb, bucket, table
        self._policy, self._wall, self._log = policy, wall, log
        self._modes = ModeReader(ssm, parameter, wall, mono)

    def handle(self, event) -> dict:
        check_event(event)
        if policy_problems(self._policy):
            # No hashes to put into a record, so there is none; the answer still says "escalate".
            decisions = [
                {"run_id": event["run_id"], **decide(i["task"], i["predictions"], self._policy, None)}
                for i in event["items"]
            ]
            return self._answer(event, decisions, repeated=False)
        records, repeated = self._store(event, self._decide_all(event))
        self._queue(records, record_key(event["run_id"], event["batch_no"]), event)
        return self._answer(event, records, repeated)

    def _decide_all(self, event) -> list[dict]:
        request_sha256, records, failed = sha256_obj(event), [], False
        for item in event["items"]:
            value, version, age = (None, None, None) if failed else self._modes.read()
            failed = value is None  # one timeout per batch, not one per task
            made = decide(item["task"], item["predictions"], self._policy, value,
                          allow_uncertified=event["source"] == "drill")
            now = datetime.fromtimestamp(self._wall(), timezone.utc)
            records.append({
                "schema": "decision-record/v1", "run_id": event["run_id"],
                "batch_no": event["batch_no"], "seq_no": item["seq_no"], "source": event["source"],
                "request_sha256": request_sha256, **made,
                "cutoff_applied": None if made["score"] is None else self._policy["cutoff"],
                "mode": _mode_name(value), "mode_version": version, "mode_age_ms": age,
                "decided_at": now.strftime("%Y-%m-%dT%H:%M:%S.") + f"{now.microsecond // 1000:03d}Z",
                "synthetic": True,
            })
        return records

    def _store(self, event, records):
        """Writes the record once; an existing one wins. Returns (records, repeated)."""
        key = record_key(event["run_id"], event["batch_no"])
        body = b"".join(canonical_bytes(r) for r in records)
        for attempt in range(3):
            try:
                self._s3.put_object(Bucket=self._bucket, Key=key, Body=body, IfNoneMatch="*",
                                    ContentType="application/x-ndjson")
                return records, False
            except Exception as exc:
                code, status = _error(exc)
                if code == "PreconditionFailed" or status == 412:
                    break
                if not (code == "ConditionalRequestConflict" or status == 409) or attempt == 2:
                    raise
        stored = self._s3.get_object(Bucket=self._bucket, Key=key)["Body"].read().decode("utf-8")
        first = [json.loads(line) for line in stored.splitlines()]
        if not first or any(r["request_sha256"] != records[0]["request_sha256"] for r in first):
            raise IdempotencyConflict(f"idempotency_conflict: {key}")
        return first, True

    def _queue(self, records, key, event) -> None:
        """One item per escalated task. A repeat fills in what a crash left out."""
        rows = {i["task"]["task_id"]: i["predictions"] for i in event["items"]}
        for record in records:
            if record["decision"] != "escalate":
                continue
            values = {f: record[f] for f in QUEUE_FIELDS}
            values |= {"status": "open", "record_key": key, "created_at": record["decided_at"]}
            for arm in ("model", "rules"):  # proposals for the person, not labels
                preds = [r["pred"] for r in rows[record["task_id"]] if r["arm"] == arm]
                values[f"{arm}_pred"] = preds[0] if preds else None
            item = {
                name: {"NULL": True} if v is None else {"S": v} if isinstance(v, str) else {"N": repr(v)}
                for name, v in values.items()
            }
            try:
                self._dynamodb.put_item(TableName=self._table, Item=item,
                                        ConditionExpression="attribute_not_exists(task_id)")
            except Exception as exc:
                if _error(exc)[0] != "ConditionalCheckFailedException":
                    raise

    def _answer(self, event, decisions, repeated) -> dict:
        self._log(json.dumps({
            "run_id": event["run_id"], "batch_no": event["batch_no"], "repeated": repeated,
            "reasons": dict(sorted(Counter(d["reason"] for d in decisions).items())),
        }, sort_keys=True))
        return {
            "run_id": event["run_id"], "batch_no": event["batch_no"], "repeated": repeated,
            "decisions": [{f: d[f] for f in OUTPUT_FIELDS} for d in decisions],
        }


_decider = None


def handler(event, context=None):
    global _decider
    if _decider is None:
        import boto3
        from botocore.config import Config

        quick = Config(connect_timeout=1, read_timeout=1, retries={"total_max_attempts": 1})
        _decider = Decider(
            boto3.client("s3"), boto3.client("dynamodb"), boto3.client("ssm", config=quick),
            os.environ["RUNS_BUCKET"], os.environ["ESCALATIONS_TABLE"], os.environ["MODE_PARAMETER"],
            load_policy(),
        )
    return _decider.handle(event)
