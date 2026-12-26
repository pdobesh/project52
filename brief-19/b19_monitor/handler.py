"""Lambda entry point of rl-ds-monitor: switch, S3 and metrics around the common monitor function.

Every invocation looks for drill runs under drill/ that have an index and no result, runs all their
batches through ``monitor.process_batch`` and writes state, alerts and the result under
monitor/<drill_run_id>/. Nothing is computed here. boto3 and the detectors (numpy, scipy) are imported
late, so that tests need no boto3 and an empty invocation stays cheap. Log lines hold run IDs, counts,
times and error codes only: no data rows, bucket names or ARNs.
"""

import datetime
import hashlib
import json
import os
import re
import time
from pathlib import Path

SWITCH_NAME = "/rl/ds/monitor/enabled"
NAMESPACE = "RL/DS"
METRICS = {
    "data-drift": "DataDriftAlerts",
    "prediction-drift": "PredictionDriftAlerts",
    "accuracy": "AccuracyAlerts",
}
HEARTBEAT = "MonitorHeartbeat"
MONITOR_PREFIX = "monitor/"
RUN_ID = re.compile(r"dr-\d{8}T\d{6}Z-[0-9a-f]{8}")
INDEX_SCHEMA = "b19-drill-index/v1"
STATE_SCHEMA = "b19-run-state/v1"
RESULT_SCHEMA = "b19-monitor-result/v1"
MAX_BATCHES = 60
LABEL_DELAY = 3
MAX_INDEX_AGE_S = 3 * 3600
MIN_REMAINING_MS = 60_000
SAVE_EVERY = 20
PLAN_DIR = Path(__file__).resolve().parent.parent / "plan"


class DataError(Exception):
    """A defect of the run's data. It is permanent: the run gets a result with status `rejected`."""

    def __init__(self, reason):
        super().__init__(reason)
        self.reason = reason


class Taken(Exception):
    """Another invocation wrote the state or the result first."""


class SwitchedOff(Exception):
    pass


class OutOfTime(Exception):
    pass


def _log(event, **fields):
    print(json.dumps({"event": event, **fields}, sort_keys=True))


def _code(error):
    response = getattr(error, "response", None)
    if isinstance(response, dict):
        return str(response.get("Error", {}).get("Code", type(error).__name__))
    return type(error).__name__


def _dumps(obj):
    # Full float precision, so that a resumed run computes what one pass computes.
    return (json.dumps(obj, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n").encode("utf-8")


def _sha256(data):
    return hashlib.sha256(data).hexdigest()


def _stamp(moment):
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ")


def _load_monitor():
    """(process_batch, thresholds, reference) from the package."""
    from b19_monitor import monitor, reference

    return (
        monitor.process_batch,
        monitor.load_thresholds(PLAN_DIR / "thresholds-v1.json"),
        reference.load_reference(PLAN_DIR / "reference-summary-v1.json"),
    )


def switch_on(ssm):
    """Only the exact value `true` is on; anything unreadable is off. No cache: read at every use."""
    try:
        return ssm.get_parameter(Name=SWITCH_NAME)["Parameter"]["Value"] == "true"
    except Exception as error:  # noqa: BLE001 - unreadable means off
        _log("switch-unreadable", code=_code(error))
        return False


class Monitor:
    def __init__(self, s3, ssm, cloudwatch, bucket, input_prefix="drill/", package_sha256="", plan_sha256="",
                 load=_load_monitor, now=None):
        self.s3 = s3
        self.ssm = ssm
        self.cloudwatch = cloudwatch
        self.bucket = bucket
        self.input_prefix = input_prefix
        self.package_sha256 = package_sha256
        self.plan_sha256 = plan_sha256
        self.load = load
        self.now = now or (lambda: datetime.datetime.now(datetime.timezone.utc))
        self._loaded = None

    def _require_on(self):
        """Called before every write and metric call, so that a run stops as soon as the switch is off."""
        if not switch_on(self.ssm):
            raise SwitchedOff()

    # S3

    def _get(self, key):
        """(bytes, etag, last_modified), or None when there is no such object."""
        try:
            response = self.s3.get_object(Bucket=self.bucket, Key=key)
        except Exception as error:
            if _code(error) in ("NoSuchKey", "404"):
                return None
            # ListBucket is limited to prefixes, so S3 may answer AccessDenied for a missing object.
            if _code(error) == "AccessDenied" and not self._listed(key):
                return None
            raise
        return response["Body"].read(), response["ETag"], response["LastModified"]

    def _listed(self, key):
        page = self.s3.list_objects_v2(Bucket=self.bucket, Prefix=key, MaxKeys=1)
        return any(item["Key"] == key for item in page.get("Contents", []))

    def _put(self, key, body, **condition):
        self._require_on()
        try:
            return self.s3.put_object(Bucket=self.bucket, Key=key, Body=body, **condition)["ETag"]
        except Exception as error:
            if condition and _code(error) in ("PreconditionFailed", "ConditionalRequestConflict", "412", "409"):
                raise Taken() from None
            raise

    def _run_ids(self):
        found, token = [], {}
        while True:
            page = self.s3.list_objects_v2(Bucket=self.bucket, Prefix=self.input_prefix, Delimiter="/", **token)
            for item in page.get("CommonPrefixes", []):
                name = item["Prefix"][len(self.input_prefix):].rstrip("/")
                if RUN_ID.fullmatch(name):
                    found.append(name)
            if not page.get("IsTruncated"):
                return sorted(found)
            token = {"ContinuationToken": page["NextContinuationToken"]}

    def _pending(self, failed):
        """(run_id, index bytes) of the unprocessed runs, oldest first."""
        pending = []
        for run_id in self._run_ids():
            try:
                if self._get(f"{MONITOR_PREFIX}{run_id}/result.json") is not None:
                    continue
                index = self._get(f"{self.input_prefix}{run_id}/index.json")
            except Exception as error:  # noqa: BLE001 - transient, the other runs go on
                _log("run-error", drill_run_id=run_id, code=_code(error))
                failed.append(run_id)
                continue
            if index is None:
                continue
            if (self.now() - index[2]).total_seconds() >= MAX_INDEX_AGE_S:
                _log("run-expired", drill_run_id=run_id)
                continue
            pending.append((run_id, index[0]))
        return pending

    # One run

    def _check_index(self, run_id, raw, thresholds, reference):
        try:
            index = json.loads(raw)
            n_batches = index["n_batches"]
            objects = {item["path"]: item["sha256"] for item in index["objects"]}
            if index["schema"] != INDEX_SCHEMA or index["drill_run_id"] != run_id:
                raise DataError("index_shape")
            if type(n_batches) is not int or not 1 <= n_batches <= MAX_BATCHES:
                raise DataError("index_shape")
        except (ValueError, KeyError, TypeError):
            raise DataError("index_shape") from None
        needed = [f"batches/batch-{b:02d}.ndjson" for b in range(n_batches)]
        needed += [f"labels/batch-{b:02d}.ndjson" for b in range(n_batches - LABEL_DELAY)]
        if any(path not in objects for path in needed):
            raise DataError("index_incomplete")
        if index.get("thresholds_sha256") != thresholds["sha256"]:
            raise DataError("thresholds_mismatch")
        if index.get("reference_sha256") != reference["sha256"]:
            raise DataError("reference_mismatch")
        return n_batches, objects

    def _rows(self, run_id, objects, kind, batch_no):
        # The key is built from the batch number, never taken from the index.
        path = f"{kind}/batch-{batch_no:02d}.ndjson"
        found = self._get(f"{self.input_prefix}{run_id}/{path}")
        if found is None:
            raise DataError("object_missing")
        if _sha256(found[0]) != objects[path]:
            raise DataError("hash_mismatch")
        try:
            rows = [json.loads(line) for line in found[0].splitlines() if line]
        except ValueError:
            raise DataError("row_shape") from None
        if not all(isinstance(row, dict) for row in rows):
            raise DataError("row_shape")
        return rows

    def _save(self, run_id, state, etag):
        condition = {"IfMatch": etag} if etag else {"IfNoneMatch": "*"}
        return self._put(f"{MONITOR_PREFIX}{run_id}/state.json", _dumps(state), **condition)

    def _load_state(self, run_id, hashes):
        found = self._get(f"{MONITOR_PREFIX}{run_id}/state.json")
        fresh = {
            "schema": STATE_SCHEMA, "drill_run_id": run_id, **hashes, "next_batch": 0, "status": "running",
            "detector_state": None, "alerts": [], "started_at": _stamp(self.now()),
        }
        if found is None:
            return fresh, None
        try:
            state = json.loads(found[0])
            if state["schema"] == STATE_SCHEMA and all(state[name] == value for name, value in hashes.items()):
                return state, found[1]
        except (ValueError, KeyError, TypeError):
            pass
        _log("state-discarded", drill_run_id=run_id)
        return fresh, found[1]

    def _compute(self, run_id, raw_index, remaining_ms):
        process_batch, thresholds, reference = self._loaded
        n_batches, objects = self._check_index(run_id, raw_index, thresholds, reference)
        hashes = {
            "index_sha256": _sha256(raw_index),
            "thresholds_sha256": thresholds["sha256"],
            "reference_sha256": reference["sha256"],
        }
        state, etag = self._load_state(run_id, hashes)
        unsaved = 0
        while state["next_batch"] < n_batches:
            if remaining_ms() < MIN_REMAINING_MS:
                if unsaved:
                    self._save(run_id, state, etag)
                raise OutOfTime()
            batch_no = state["next_batch"]
            rows = self._rows(run_id, objects, "batches", batch_no)
            labels = []
            if batch_no >= LABEL_DELAY:
                labels = self._rows(run_id, objects, "labels", batch_no - LABEL_DELAY)
            try:
                detector_state, alarms = process_batch(
                    batch_no, rows, labels, state["detector_state"], thresholds, reference
                )
            except (ValueError, KeyError, TypeError, OverflowError):
                raise DataError("batch_rejected") from None
            state["detector_state"] = detector_state
            state["alerts"].extend(alarms)
            state["next_batch"] = batch_no + 1
            unsaved += 1
            if unsaved == SAVE_EVERY and state["next_batch"] < n_batches:
                etag = self._save(run_id, state, etag)
                unsaved = 0
        if state["status"] != "computed":
            state["status"] = "computed"
            self._save(run_id, state, etag)
        return n_batches, state

    def _result(self, run_id, status, reason, n_batches, alerts, hashes, started_at):
        first = {}
        for name in METRICS:
            alarm = next((a for a in alerts if a["monitor"] == name), None)
            first[name] = None if alarm is None else {"batch": alarm["batch"], "channel": alarm["channel"]}
        _, thresholds, reference = self._loaded
        return {
            "schema": RESULT_SCHEMA,
            "drill_run_id": run_id,
            "status": status,
            "reason": reason,
            "n_batches": n_batches,
            "n_alerts": {name: sum(a["monitor"] == name for a in alerts) for name in METRICS},
            "first_alarm": first,
            "alerts_sha256": hashes.get("alerts_sha256"),
            "index_sha256": hashes["index_sha256"],
            "thresholds_sha256": thresholds["sha256"],
            "reference_sha256": reference["sha256"],
            "package_sha256": self.package_sha256,
            "plan_sha256": self.plan_sha256,
            "started_at": started_at,
            "finished_at": _stamp(self.now()),
        }

    def _metrics(self, values):
        self.cloudwatch.put_metric_data(
            Namespace=NAMESPACE,
            MetricData=[{"MetricName": name, "Value": value, "Unit": "Count"} for name, value in values.items()],
        )

    def _process(self, run_id, raw_index, remaining_ms):
        started = time.monotonic()
        result_key = f"{MONITOR_PREFIX}{run_id}/result.json"
        try:
            n_batches, state = self._compute(run_id, raw_index, remaining_ms)
        except DataError as error:
            result = self._result(run_id, "rejected", error.reason, None, [],
                                  {"index_sha256": _sha256(raw_index)}, _stamp(self.now()))
            self._put(result_key, _dumps(result), IfNoneMatch="*")
            _log("run-rejected", drill_run_id=run_id, code=error.reason)
            return
        alerts = state["alerts"]
        body = b"".join(_dumps(alarm) for alarm in alerts)
        self._put(f"{MONITOR_PREFIX}{run_id}/alerts.ndjson", body)
        self._require_on()
        self._metrics({metric: sum(a["monitor"] == name for a in alerts) for name, metric in METRICS.items()})
        hashes = {"index_sha256": state["index_sha256"], "alerts_sha256": _sha256(body)}
        result = self._result(run_id, "done", None, n_batches, alerts, hashes, state["started_at"])
        self._put(result_key, _dumps(result), IfNoneMatch="*")
        _log("run-done", drill_run_id=run_id, n_batches=n_batches, n_alerts=len(alerts),
             seconds=round(time.monotonic() - started, 1))

    # One invocation

    def invoke(self, remaining_ms):
        if not switch_on(self.ssm):
            _log("switch-off")
            return {"status": "off"}
        failed, done, status = [], 0, "ok"
        for run_id, raw_index in self._pending(failed):
            if remaining_ms() < MIN_REMAINING_MS:
                _log("out-of-time", drill_run_id=run_id)
                break
            if not switch_on(self.ssm):
                _log("switch-off")
                return {"status": "off"}
            try:
                if self._loaded is None:
                    self._loaded = self.load()
                self._process(run_id, raw_index, remaining_ms)
                done += 1
            except OutOfTime:
                _log("out-of-time", drill_run_id=run_id)
                break
            except SwitchedOff:
                _log("switch-off", drill_run_id=run_id)
                return {"status": "off"}
            except Taken:
                _log("run-taken", drill_run_id=run_id)
            except Exception as error:  # noqa: BLE001 - transient, the other runs go on
                _log("run-error", drill_run_id=run_id, code=_code(error))
                failed.append(run_id)
        if failed:
            # No heartbeat: repeated failures must raise the heartbeat alarm.
            raise RuntimeError(f"{len(failed)} run(s) failed")
        if not switch_on(self.ssm):
            _log("switch-off")
            return {"status": "off"}
        self._metrics({**{metric: 0 for metric in METRICS.values()}, HEARTBEAT: 1})
        _log("invocation-done", runs=done)
        return {"status": status, "runs": done}


def _clients():
    import boto3
    from botocore.config import Config

    _log("runtime", boto3=boto3.__version__)
    short = Config(connect_timeout=2, read_timeout=2, retries={"total_max_attempts": 2})
    return boto3.client("s3"), boto3.client("ssm", config=short), boto3.client("cloudwatch")


_CLIENTS = None


def lambda_handler(event, context):
    global _CLIENTS
    if _CLIENTS is None:
        _CLIENTS = _clients()
    monitor = Monitor(
        *_CLIENTS,
        bucket=os.environ["RUNS_BUCKET"],
        input_prefix=os.environ["INPUT_PREFIX"],
        package_sha256=os.environ["PACKAGE_SHA256"],
        plan_sha256=os.environ["PLAN_SHA256"],
    )
    return monitor.invoke(context.get_remaining_time_in_millis)
