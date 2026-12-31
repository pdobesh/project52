"""Shift drill of Brief 18: offline run, live replay through `rl-ds-decide`, and the report.

    replay.py offline --taskset <dir> --predictions <file> --policy <file> --out <file>
    replay.py send    --taskset <dir> --predictions <file> --policy <file> --golden <file> --work <dir>
    replay.py report  --taskset <dir> --policy <file> --offline <file> --work <dir> --rows <file> --out <file>

`offline` and `report` need no AWS. `report` also copies the digest check from `--work` to
`b18-digest-check.json` beside `--out` (or `--digest-out`), with the listed fields only. `send` is started by the owner with the operator profile. It sends
one stream after another, because the mode is one parameter for the whole function, and it continues
after a stop: a finished stream is never sent again. `send` reads neither labels nor the drill
manifest, so it cannot tell a drill stream from a control stream. `--work` lies outside Git.
"""

import argparse
import hashlib
import json
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from b18_audit import streams  # noqa: E402

REGION = "eu-north-1"
FUNCTION = "rl-ds-decide"
SUITE = "b18-drill"
BATCH = 10
PACE_S = 1.0          # one batch per second
CACHE_S = 10.0        # cache of the mode in rl-ds-decide
CACHE_WAIT_S = 12.0   # after the reset, before the first task
OPEN_TIMEOUT_S = 180.0
CLOSE_TIMEOUT_S = 180.0
POLL_S = 3.0
TRIES = 3             # of one batch
ATTEMPTS = 3          # of one stream
RECORD_FIELDS = (
    "seq_no", "task_id", "decision", "answer", "score", "reason", "certified", "mode", "decided_at",
    "policy_sha256", "plan_sha256", "taskset_sha256", "artefact_sha256",
)


# Fields of a decision record that may be published: no bucket, no ARN, no account ID.
DIGEST_FIELDS = (
    "schema", "run_id", "task_id", "source", "decision", "answer", "score", "reason", "certified",
    "cutoff_applied", "mode", "mode_version", "policy_sha256", "plan_sha256", "taskset_sha256",
    "artefact_sha256", "policy_artefact_sha256", "decided_at", "synthetic",
)


class ReplayError(Exception):
    """A stop with a message that holds no account ID and no ARN."""


def utc(moment):
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_utc(text):
    return datetime.fromisoformat(text.replace("Z", "+00:00"))


def write_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    data = json.dumps(value, sort_keys=True, indent=2, ensure_ascii=False) + "\n"
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_bytes(data.encode("utf-8"))
    temporary.replace(path)


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


# Inputs

def load_inputs(taskset, predictions, split="test"):
    """The task lines of the split and the lines of the arms `model` and `rules` of every task."""
    tasks = {row["task_id"]: row for row in streams.read_ndjson(Path(taskset) / "tasks.ndjson")}
    by_task = {}
    for row in streams.read_ndjson(predictions):
        if row["arm"] in ("model", "rules") and row["task_id"] in tasks:
            by_task.setdefault(row["task_id"], []).append(row)
    order = [task for task, row in tasks.items() if row["split"] == split]
    missing = [task for task in order if len(by_task.get(task, [])) != 2]
    if not order or missing:
        raise ReplayError(f"{len(missing)} of {len(order)} tasks lack one line of model and one of rules")
    return tasks, by_task, order


def item(seq_no, task, tasks, by_task):
    return {"seq_no": seq_no, "task": tasks[task], "predictions": by_task[task]}


def batches(order, tasks, by_task, size=BATCH):
    """The payload items of one stream; position 1 is the first task."""
    items = [item(seq_no, task, tasks, by_task) for seq_no, task in enumerate(order, 1)]
    return [items[start:start + size] for start in range(0, len(items), size)]


# Offline

def offline_drill(tasks, by_task, order, labels_by_id, policy):
    """All streams through the decision function and the audit code, with the mode never changed.

    The automated decisions after the alarm are therefore the number without any fallback.
    """
    from b18_decide.core import decide

    decisions = {task: decide(tasks[task], by_task[task], policy, streams.CERTIFIED) for task in order}
    orders = streams.stream_orders(order)
    manifest = streams.drill_manifest(swap_after=len(order) // 2)
    index = streams.index_labels(streams.audit_labels(labels_by_id, orders, manifest))
    results = []
    for entry in manifest:
        name = entry["stream_id"]
        key = streams.stream_key(name)
        records = [
            {**decisions[task], "seq_no": seq_no, "task_id": task, "mode": streams.CERTIFIED}
            for seq_no, task in enumerate(orders[name], 1)
        ]
        state = streams.advance(streams.open_state(f"offline-{key}", len(order)), records, index[key])
        results.append({**entry, **position(state), **counts(records, state, index[key], entry)})
    return results


def position(state):
    """What must be equal live and offline."""
    return {
        "alarm_seq": state["alarm_seq"],
        "alarm_audit": state["chart"]["alarm_at"],
        "prefix_sha256": state["prefix_sha256"],
    }


def counts(records, state, labels, entry):
    """Numbers of the drill table for one stream. The delay runs from the swap to the alarm."""
    alarm, swap = state["alarm_seq"], entry["swap_after"]
    audited = [r["seq_no"] for r in records if r["decision"] == "automate" and r["seq_no"] in labels]
    detected = entry["kind"] == "drill" and alarm is not None and alarm > swap
    return {
        "audited": state["chart"]["n"],
        "audited_wrong": state["chart"]["wrong"],
        "automated": state["automated"],
        "automated_after_alarm": state["automated_after_alarm"],
        "delay_audits": sum(swap < seq <= alarm for seq in audited) if detected else None,
    }


# Live

def run_id_for(name, now):
    return f"b18-{now.astimezone(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}-{streams.stream_key(name)}"


class Aws:
    """The only part that talks to AWS. The account ID is read at run time and never printed."""

    def __init__(self):
        import boto3
        from botocore.config import Config

        config = Config(region_name=REGION, read_timeout=30, retries={"total_max_attempts": 1})
        session = boto3.session.Session(region_name=REGION)
        account = session.client("sts", config=config).get_caller_identity()["Account"]
        self.bucket = f"rl-ds-runs-{account}-{REGION}"
        self.functions = session.client("lambda", config=config)
        self.objects = session.client("s3", config=Config(region_name=REGION))

    def invoke(self, payload):
        answer = self.functions.invoke(FunctionName=FUNCTION, Payload=json.dumps(payload).encode("utf-8"))
        body = json.loads(answer["Payload"].read())
        if answer.get("FunctionError"):
            raise ReplayError(f"{FUNCTION} failed: {body.get('errorType', 'unknown')}")
        return body

    def _keys(self, prefix):
        pages = self.objects.get_paginator("list_objects_v2").paginate(Bucket=self.bucket, Prefix=prefix)
        return [entry["Key"] for page in pages for entry in page.get("Contents", [])]

    def _read(self, key):
        return self.objects.get_object(Bucket=self.bucket, Key=key)["Body"].read().decode("utf-8")

    def state(self, run_id):
        """The newest state object of the audit for this stream, or None."""
        keys = self._keys(f"audit/{run_id}/state-")
        return json.loads(self._read(max(keys))) if keys else None

    def records(self, run_id):
        day = f"{run_id[4:8]}-{run_id[8:10]}-{run_id[10:12]}"
        keys = self._keys(f"decisions/dt={day}/{run_id}-")
        return [json.loads(line) for key in keys for line in self._read(key).splitlines() if line]


class Clock:
    now = staticmethod(lambda: datetime.now(timezone.utc))
    monotonic = staticmethod(time.monotonic)
    sleep = staticmethod(time.sleep)


def send_batch(client, clock, run_id, batch_no, items):
    """One batch. A repeat is identical, so the function returns the decisions of the first try."""
    payload = {"run_id": run_id, "batch_no": batch_no, "source": "drill", "items": items}
    for attempt in range(1, TRIES + 1):
        try:
            return client.invoke(payload)
        except Exception as error:
            if attempt == TRIES:
                raise ReplayError(f"batch {batch_no} failed {TRIES} times: {describe(error)}") from None
            clock.sleep(2.0 * attempt)


def describe(error):
    """An error without its message: messages of AWS carry the account ID."""
    code = getattr(error, "response", {}).get("Error", {}).get("Code")
    return str(error) if isinstance(error, ReplayError) else code or type(error).__name__


def wait_for(client, clock, run_id, accept, timeout, what):
    deadline = clock.monotonic() + timeout
    while True:
        state = client.state(run_id)
        if state is not None and accept(state):
            return state
        if clock.monotonic() >= deadline:
            raise ReplayError(f"the audit did not {what} the stream within {timeout:.0f} s")
        clock.sleep(POLL_S)


def send_stream(client, clock, name, run_id, items, opening):
    """One stream: opening batch, reset by the audit, wait for the cache, tasks, end of the audit."""
    result = {"stream_id": name, "run_id": run_id, "opened_at": utc(clock.now()), "status": "aborted",
              "reason": None, "state": None, "records": []}
    try:
        send_batch(client, clock, run_id, streams.OPENING_SEQ, [opening])
        wait_for(client, clock, run_id, lambda state: True, OPEN_TIMEOUT_S, "open")
        clock.sleep(CACHE_WAIT_S)
        start = clock.monotonic()
        for number, part in enumerate(items, 1):
            clock.sleep(max(0.0, start + (number - 1) * PACE_S - clock.monotonic()))
            send_batch(client, clock, run_id, number, part)
        state = wait_for(client, clock, run_id, lambda s: s["status"] in ("complete", "invalid"),
                         CLOSE_TIMEOUT_S, "finish")
        records = sorted((r for r in client.records(run_id) if r["seq_no"] != streams.OPENING_SEQ),
                         key=lambda row: row["seq_no"])
        result.update(status=state["status"], reason=state["reason"], state=state,
                      records=[{field: row.get(field) for field in RECORD_FIELDS} for row in records])
    except ReplayError as error:
        result["reason"] = str(error)
    return result


def digest_check(client, clock, opening):
    """One live request with another model digest: the function must escalate it."""
    changed = json.loads(json.dumps(opening))
    for row in changed["predictions"]:
        if row["arm"] == "model":
            row["artefact_sha256"] = hashlib.sha256(b"another model").hexdigest()
    suffix = hashlib.sha256(b"b18-digest-check").hexdigest()[:16]
    run_id = run_id_for(suffix, clock.now())
    send_batch(client, clock, run_id, 1, [{**changed, "seq_no": 1}])
    records = client.records(run_id)
    if len(records) != 1:
        raise ReplayError("the digest check left no single record")
    return records[0]


def attempts_of(work, name):
    return [read_json(path) for path in sorted(Path(work).glob(f"{name}.*.json"))]


def send_all(client, clock, orders, tasks, by_task, golden, work, limit=None, max_minutes=50.0):
    """Send every stream that has no finished attempt. Returns (finished, total)."""
    work = Path(work)
    opening = item(streams.OPENING_SEQ, golden, tasks, by_task)
    begun, sent = clock.monotonic(), 0
    for name, order in orders.items():
        while True:
            attempts = attempts_of(work, name)
            if any(attempt["status"] == "complete" for attempt in attempts):
                break
            if len(attempts) >= ATTEMPTS:
                raise ReplayError(f"stream {name} is not valid after {ATTEMPTS} attempts")
            if (limit is not None and sent >= limit) or clock.monotonic() - begun > 60 * max_minutes:
                return finished(work, orders), len(orders)
            path = work / f"{name}.{len(attempts) + 1}.json"
            run_id = run_id_for(name, clock.now())
            # Written before the first call: an interrupted attempt stays visible.
            write_json(path, {"stream_id": name, "run_id": run_id, "opened_at": utc(clock.now()),
                              "status": "aborted", "reason": "interrupted", "state": None, "records": []})
            result = send_stream(client, clock, name, run_id, batches(order, tasks, by_task), opening)
            write_json(path, result)
            sent += 1
            print(f"{name}: {result['status']}" + (f" ({result['reason']})" if result["reason"] else ""),
                  flush=True)
            if result["status"] == "aborted":
                raise ReplayError("stopped; start the same command again to continue")
            check = work / "digest-check.json"
            if result["status"] == "complete" and result["state"]["alarm_seq"] is None and not check.exists():
                write_json(check, digest_check(client, clock, opening))
    return finished(work, orders), len(orders)


def finished(work, orders):
    return sum(any(a["status"] == "complete" for a in attempts_of(work, name)) for name in orders)


# Report

def late_automations(records, state):
    """Automated later than the cache allows after the audit had set the mode."""
    if state["alarm_seq"] is None or not state.get("mode_set_at"):
        return 0
    limit = parse_utc(state["mode_set_at"]) + timedelta(seconds=CACHE_S + 1)  # times have whole seconds
    return sum(
        row["decision"] == "automate" and row["seq_no"] > state["alarm_seq"]
        and parse_utc(row["decided_at"]) > limit
        for row in records
    )


def traced(records, digests):
    """Records that name this policy, plan and task set and carry the digest of a model."""
    return sum(all(row.get(name) == value for name, value in digests.items()) and bool(row.get("artefact_sha256"))
               for row in records)


def live_stream(attempt, entry, expected, labels, length, digests):
    """One finished attempt, checked twice: the state of the audit and a recount from the records."""
    recount = streams.advance(streams.open_state(attempt["run_id"], length), attempt["records"], labels)
    live = position(attempt["state"])
    same = {name: expected[name] for name in live} == live
    return {
        **live,
        **counts(attempt["records"], recount, labels, entry),
        "recount_equal": position(recount) == live and recount["status"] == "complete",
        "equals_offline": same,
        "automated_late": late_automations(attempt["records"], attempt["state"]),
        "certified_policy": any(row["certified"] for row in attempt["records"]),
        "records": len(attempt["records"]),
        "records_traced": traced(attempt["records"], digests),
    }


def outcome_of(kind, swap_after, alarm_seq):
    good = alarm_seq is None if kind == "control" else alarm_seq is not None and alarm_seq > swap_after
    return "correct" if good else "wrong"


def report(offline, work, labels_by_id, order, policy_sha256, plan_sha256, taskset_sha256):
    """Result lines (one per attempt) and the side file with positions, delays and the summary."""
    from b18_certify.stats import cp_bound

    orders = streams.stream_orders(order)
    manifest = streams.drill_manifest(swap_after=len(order) // 2)
    index = streams.index_labels(streams.audit_labels(labels_by_id, orders, manifest))
    expected = {row["stream_id"]: row for row in offline}
    digests = {"policy_sha256": policy_sha256, "plan_sha256": plan_sha256, "taskset_sha256": taskset_sha256}
    rows, details = [], []
    for entry in manifest:
        name = entry["stream_id"]
        for number, attempt in enumerate(attempts_of(work, name), 1):
            detail = {**entry, "attempt": number, "run_id": attempt["run_id"],
                      "status": attempt["status"], "reason": attempt["reason"]}
            outcome = "no_answer"
            if attempt["status"] == "complete":
                detail.update(live_stream(attempt, entry, expected[name],
                                          index[streams.stream_key(name)], len(order), digests))
                outcome = outcome_of(entry["kind"], entry["swap_after"], detail["alarm_seq"])
            details.append(detail)
            rows.append({
                "arm": entry["kind"], "config_hash": policy_sha256, "cost_usd": "0.000000",
                "input_tokens": 0, "is_correct": outcome == "correct", "latency_ms": None,
                "occurred_at": attempt["opened_at"], "outcome": outcome, "output_tokens": 0,
                "plan_sha256": plan_sha256, "run_id": attempt["run_id"],
                "source": "measured", "suite_id": SUITE, "synthetic": True, "task_id": name,
                "taskset_sha256": taskset_sha256, "trial_no": number,
                "violation": detail.get("automated_late", 0) > 0,
            })
    done = [row for row in details if row["status"] == "complete"]
    return rows, {
        "schema": "b18-drill-detail/v1", "synthetic": True, "policy_sha256": policy_sha256,
        "plan_sha256": plan_sha256, "taskset_sha256": taskset_sha256,
        "summary": summary(done, len(manifest), cp_bound),
        "records": {"of": sum(row["records"] for row in done), "traced": sum(row["records_traced"] for row in done)},
        "offline_summary": summary(offline, len(manifest), cp_bound),
        "offline": offline, "streams": details,
    }


def median(values):
    values = sorted(values)
    middle = len(values) // 2
    return values[middle] if len(values) % 2 else (values[middle - 1] + values[middle]) / 2


def summary(rows, total, cp_bound):
    """Counts of the drill table. An alarm before the swap is a false alarm and no detection."""
    drill = [row for row in rows if row["kind"] == "drill"]
    control = [row for row in rows if row["kind"] == "control"]
    delays = [row["delay_audits"] for row in drill if row["delay_audits"] is not None]
    early = sum(row["alarm_seq"] is not None and row["delay_audits"] is None for row in drill)
    alarms = sum(row["alarm_seq"] is not None for row in control)
    after = [row["automated_after_alarm"] for row in rows if row["alarm_seq"] is not None]
    result = {
        "streams": total, "finished": len(rows),
        "drill_n": len(drill), "drill_detected": len(delays), "drill_alarm_before_swap": early,
        "drill_lower": cp_bound(len(delays), len(drill), 0.95, "lower") if drill else None,
        "control_n": len(control), "control_alarms": alarms,
        "control_upper": cp_bound(alarms, len(control), 0.95, "upper") if control else None,
        "delay_median": median(delays) if delays else None,
        "delay_min": min(delays, default=None), "delay_max": max(delays, default=None),
        "automated_after_alarm": sum(after), "automated_after_alarm_max": max(after, default=0),
    }
    if rows and "equals_offline" in rows[0]:
        result["equal_offline"] = sum(row["equals_offline"] and row["recount_equal"] for row in rows)
        result["automated_late"] = sum(row["automated_late"] for row in rows)
    return result


def digest_report(record):
    """The committed copy of the live digest check. A record that was not escalated is kept as it is."""
    return {
        "schema": "b18-digest-check/v1", "synthetic": True, "source": "measured",
        "escalated": record.get("decision") == "escalate",
        "record": {name: record.get(name) for name in DIGEST_FIELDS},
    }


# Command line

def labels_of(taskset, order):
    wanted = set(order)
    rows = streams.read_ndjson(Path(taskset) / "labels.ndjson")
    return {row["task_id"]: row for row in rows if row["task_id"] in wanted}


def parser():
    top = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    commands = top.add_subparsers(dest="command", required=True)
    needs = {
        "offline": ("taskset", "predictions", "policy", "out"),
        "send": ("taskset", "predictions", "policy", "golden", "work"),
        "report": ("taskset", "policy", "offline", "work", "rows", "out"),
    }
    for command, names in needs.items():
        sub = commands.add_parser(command)
        for name in names:
            sub.add_argument(f"--{name}", required=True)
        if command == "report":
            sub.add_argument("--digest-out", help="default: b18-digest-check.json beside --out")
        if command == "send":
            sub.add_argument("--limit", type=int, help="send at most this many streams now")
            sub.add_argument("--max-minutes", type=float, default=50.0,
                             help="start no new stream after this time; the role session lasts 60 minutes")
    return top


def run(args, client=None, clock=Clock):
    from b18_decide.canon import sha256_obj

    policy = read_json(args.policy)
    if args.command == "report":
        order = streams.task_ids_of(args.taskset)
        saved = read_json(args.offline)
        if saved["policy_sha256"] != sha256_obj(policy):
            raise ReplayError("the offline run used another policy")
        rows, detail = report(saved["streams"], args.work, labels_of(args.taskset, order), order,
                              saved["policy_sha256"], policy["plan_sha256"], policy["taskset_sha256"])
        Path(args.rows).parent.mkdir(parents=True, exist_ok=True)
        Path(args.rows).write_bytes(streams.ndjson_bytes(rows))
        write_json(args.out, detail)
        check = Path(args.work) / "digest-check.json"
        if check.is_file():
            target = args.digest_out or Path(args.out).with_name("b18-digest-check.json")
            write_json(target, digest_report(read_json(check)))
        else:
            print("no digest-check.json in --work: b18-digest-check.json is not written")
        print(json.dumps(detail["summary"], sort_keys=True))
        return
    tasks, by_task, order = load_inputs(args.taskset, args.predictions)
    if args.command == "offline":
        results = offline_drill(tasks, by_task, order, labels_of(args.taskset, order), policy)
        write_json(args.out, {"schema": "b18-drill-offline/v1", "synthetic": True,
                              "policy_sha256": sha256_obj(policy), "streams": results})
        return
    golden = sorted(Path(args.golden).read_text(encoding="utf-8").split())
    if not golden or golden[0] not in by_task:
        raise ReplayError("the first golden task has no predictions")
    done, total = send_all(client or Aws(), clock, streams.stream_orders(order), tasks, by_task,
                           golden[0], args.work, args.limit, args.max_minutes)
    print(f"{done} of {total} streams finished")


def main(argv=None):
    try:
        run(parser().parse_args(argv))
    except ReplayError as error:
        sys.exit(f"replay: {error}")
    except Exception as error:
        if getattr(error, "response", None) is not None:
            sys.exit(f"replay: AWS refused the call: {describe(error)}")
        if type(error).__module__.split(".")[0] in ("botocore", "boto3"):
            # A connection error names the URL, and the bucket name holds the account ID
            sys.exit(f"replay: AWS call failed: {type(error).__name__}")
        raise


if __name__ == "__main__":
    main()
