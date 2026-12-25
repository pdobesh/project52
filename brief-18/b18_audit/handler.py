"""Lambda rl-ds-audit: every minute, the audit of the stream that is being replayed.

One run looks for the newest stream in `decisions/`, opens it (mode `certified`, empty chart), reads its
records in the order of `seq_no` and feeds the chart. At the limit it sets `escalate_all` first and writes
its state second, so a crash between the two leaves the safe mode. While a stream is open the run polls
for 45 seconds; without one it ends at once.

The state is `audit/<run_id>/state-<NNNN>.json`, each object written once. Of two runs that overlap one
loses that write and stops. The rules of the chart are in `streams.py`, which the offline drill uses too.
"""

import json
import os
import re
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

from b18_audit import streams

# Written by tools/build_package.sh, only into the package of this function.
LABELS_PATH = Path(__file__).resolve().parent / "audit-labels.ndjson"
NAMESPACE, METRIC = "RL/DS", "AuditCusum"
POLL_S = 3.0
BUDGET_S = 45.0  # the timeout of the function is 50 s
RESERVE_S = 5.0
LOOK_BACK = timedelta(minutes=30)  # a stream takes about 2 minutes
OPEN_WITHIN = timedelta(minutes=10)  # an older run_id never resets the mode
CLOCK_SKEW = timedelta(minutes=1)
LINGER = timedelta(minutes=5)  # after a stream, wait for the next one
FINAL = ("complete", "invalid")

_KEY = re.compile(r"decisions/dt=[0-9-]{10}/(b18-([0-9]{8}T[0-9]{6}Z)-([0-9a-f]{8}))-[0-9]{4}\.ndjson", re.ASCII)


class LostRace(Exception):
    """Another run wrote this state first."""


def _started_at(stamp):
    return datetime.strptime(stamp, "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc)


def _utc(moment):
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ")


def _parse(text):
    return datetime.strptime(text, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)


def _refused(error):
    response = getattr(error, "response", None) or {}
    return response.get("Error", {}).get("Code") in ("PreconditionFailed", "ConditionalRequestConflict")


class Auditor:
    def __init__(self, s3, ssm, bucket, parameter, labels, length=streams.LENGTH,
                 now=lambda: datetime.now(timezone.utc), mono=time.monotonic, sleep=time.sleep, log=print):
        self._s3, self._ssm, self._bucket, self._parameter = s3, ssm, bucket, parameter
        self._labels, self._length = labels, length  # labels: {stream_key: {seq_no: line}}
        self._now, self._mono, self._sleep, self._log = now, mono, sleep, log
        self._read_keys, self._records = {}, {}  # per run_id, within one run only

    # S3 and SSM

    def _keys(self, prefix, after=None):
        found, more = [], {"StartAfter": after} if after else {}
        while True:
            page = self._s3.list_objects_v2(Bucket=self._bucket, Prefix=prefix, **more)
            found += [entry["Key"] for entry in page.get("Contents", [])]
            if not page.get("IsTruncated"):
                return found
            more = {"ContinuationToken": page["NextContinuationToken"]}

    def _text(self, key):
        return self._s3.get_object(Bucket=self._bucket, Key=key)["Body"].read().decode("utf-8")

    def _mode(self):
        """The mode now; None when it cannot be read, so that it is written again."""
        try:
            return self._ssm.get_parameter(Name=self._parameter)["Parameter"]["Value"]
        except Exception:
            return None

    def _set_mode(self, value):
        self._ssm.put_parameter(Name=self._parameter, Value=value, Type="String", Overwrite=True)

    def _load(self, run_id):
        keys = self._keys(f"audit/{run_id}/state-")
        return json.loads(self._text(max(keys))) if keys else None

    def _save(self, state, previous):
        number = 0 if previous is None else previous["state_no"] + 1
        state = {**state, "state_no": number, "written_at": _utc(self._now())}
        body = json.dumps(state, sort_keys=True, separators=(",", ":")) + "\n"
        try:
            self._s3.put_object(Bucket=self._bucket, Key=f"audit/{state['run_id']}/state-{number:04d}.json",
                                Body=body.encode("utf-8"), IfNoneMatch="*", ContentType="application/json")
        except Exception as error:
            if _refused(error):
                raise LostRace(state["run_id"]) from None
            raise
        self._emit(state)
        return state

    def _emit(self, state):
        """The metric as a log line (embedded metric format): no right to PutMetricData, no dimensions."""
        self._log(json.dumps({
            "_aws": {"Timestamp": int(self._now().timestamp() * 1000), "CloudWatchMetrics": [
                {"Namespace": NAMESPACE, "Dimensions": [[]], "Metrics": [{"Name": METRIC, "Unit": "None"}]}]},
            METRIC: state["chart"]["s"], "run_id": state["run_id"], "status": state["status"],
            "last_seq": state["last_seq"], "alarm_seq": state["alarm_seq"],
        }, sort_keys=True))

    # One look

    def newest(self):
        """(run_id, keys of its records) of the newest known stream, or None."""
        now, by_run = self._now(), {}
        since = now - LOOK_BACK
        for day in sorted({since.date(), now.date()}):
            prefix = f"decisions/dt={day.isoformat()}/b18-"
            for key in self._keys(prefix, prefix + since.strftime("%Y%m%dT%H%M%SZ")):
                match = _KEY.fullmatch(key)
                if match and match[3] in self._labels:
                    by_run.setdefault((match[2], match[1]), []).append(key)
        if not by_run:
            return None
        (_, run_id), keys = max(by_run.items())
        return run_id, keys

    def _all_records(self, run_id, keys):
        done = self._read_keys.setdefault(run_id, set())
        records = self._records.setdefault(run_id, [])
        for key in sorted(set(keys) - done):
            records += [json.loads(line) for line in self._text(key).splitlines() if line]
            done.add(key)
        return records

    def look(self):
        """Bring the newest stream up to date. Returns its state, or None when there is nothing to audit."""
        found = self.newest()
        if found is None:
            return None
        run_id, keys = found
        state = self._load(run_id)
        if state is None:
            age = self._now() - _started_at(run_id.split("-")[1])
            if not -CLOCK_SKEW <= age <= OPEN_WITHIN:
                return None
            self._set_mode(streams.CERTIFIED)
            return self._save(streams.open_state(run_id, self._length), None)
        if state["status"] not in FINAL:
            records = self._all_records(run_id, keys)
            labels = self._labels[state["stream_key"]]
            after = streams.advance(state, records, labels)
            if after["status"] == "complete":
                again = streams.advance(streams.open_state(run_id, self._length), records, labels)
                if any(after[name] != value for name, value in again.items()):
                    after.update(status="invalid", reason="recount_mismatch")
            if after != state:
                if streams.wanted_mode(after) != streams.wanted_mode(state):
                    self._set_mode(streams.wanted_mode(after))
                    after["mode_set_at"] = _utc(self._now())
                return self._save(after, state)
        # A late double of an earlier run may have set the mode back. A clean stream is left alone, so a
        # person can always switch to escalate_all.
        if streams.wanted_mode(state) == streams.ESCALATE_ALL and self._mode() != streams.ESCALATE_ALL:
            self._set_mode(streams.ESCALATE_ALL)
        return state

    def run(self, budget=BUDGET_S):
        deadline, looks, state = self._mono() + budget, 0, None
        try:
            while True:
                state, looks = self.look(), looks + 1
                if state is None:
                    break
                if state["status"] in FINAL and self._now() - _parse(state["written_at"]) > LINGER:
                    break
                if self._mono() + POLL_S >= deadline:
                    break
                self._sleep(POLL_S)
        except LostRace:
            return {"looks": looks, "result": "another run is ahead"}
        if state is None:
            return {"looks": looks, "result": "no stream"}
        return {"looks": looks, "result": state["status"], "run_id": state["run_id"], "last_seq": state["last_seq"]}


def load_labels(path=LABELS_PATH):
    return streams.index_labels(streams.read_ndjson(path))


_labels = None


def handler(event, context):
    global _labels
    import boto3
    from botocore.config import Config

    if _labels is None:
        _labels = load_labels()
    config = Config(connect_timeout=2, read_timeout=5, retries={"total_max_attempts": 2})
    auditor = Auditor(boto3.client("s3", config=config), boto3.client("ssm", config=config),
                      os.environ["RUNS_BUCKET"], os.environ["MODE_PARAMETER"], _labels)
    return auditor.run(min(BUDGET_S, context.get_remaining_time_in_millis() / 1000 - RESERVE_S))
