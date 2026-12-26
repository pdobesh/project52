"""Live drills of Brief 19: write one run under drill/, wait for the monitor, compare, write result rows.

    python brief-19/tools/drill.py select                       the fixed streams of positions 1 to 9
    python brief-19/tools/drill.py plan --mode M --position N   job matrix and round ID (no AWS)
    python brief-19/tools/drill.py prepare --mode M --position N --out DIR    rebuild and replay (no AWS)
    python brief-19/tools/drill.py run --dir DIR                the only command that talks to AWS

`run` needs boto3, B19_RUNS_BUCKET, B19_RUN_ID and GIT_COMMIT (or GITHUB_SHA). The S3 client is passed
into every function, so the tests need no boto3. Output holds no bucket name, account or ARN.
"""

import argparse
import datetime
import hashlib
import json
import math
import os
import re
import secrets
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TASKSET_ID = "stream-v1"
N_STREAMS = 180
N_BATCHES = 60
ROWS_PER_BATCH = 200
LABEL_DELAY = 3
WAIT_S = 45 * 60
POLL_S = 30
MODES = ("eight", "repeat-one", "switch-off")
INDEX_SCHEMA = "b19-drill-index/v1"
SUITE_ID = "b19-live"
RUN_ID = re.compile(r"b19-\d{8}T\d{6}Z-[0-9a-f]{8}")
DRILL_ID = re.compile(r"dr-\d{8}T\d{6}Z-[0-9a-f]{8}")


class DrillError(Exception):
    pass


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def line(obj):
    return (json.dumps(obj, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n").encode("utf-8")


def stamp(moment):
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ")


def utcnow():
    return datetime.datetime.now(datetime.timezone.utc)


def new_id(prefix, moment):
    return f"{prefix}-{moment.strftime('%Y%m%dT%H%M%SZ')}-{secrets.token_hex(4)}"


def error_code(error):
    response = getattr(error, "response", None)
    if isinstance(response, dict):
        return str(response.get("Error", {}).get("Code", type(error).__name__))
    return type(error).__name__


# Selection of streams

def select_streams(layout, taskset_id=TASKSET_ID):
    """Positions 1 to 8: one stream per split and drift type, ordered by stream ID. 9: the covariate shift again."""
    groups = {}
    for s in range(N_STREAMS):
        stream_id = layout.stream_id(taskset_id, s)
        group = layout.drift_type_of(s) or layout.split_of(s)
        key = sha256(f"b19-live/v1/{stream_id}".encode("utf-8"))
        if group not in groups or key < groups[group][0]:
            groups[group] = (key, stream_id, s)
    if len(groups) != 8:
        raise DrillError(f"expected 8 groups of streams, found {len(groups)}")
    chosen = sorted((stream_id, s, group) for group, (_, stream_id, s) in groups.items())
    positions = [{"position": n, "stream_id": i, "s": s, "group": g} for n, (i, s, g) in enumerate(chosen, 1)]
    ninth = next(p for p in positions if p["group"] == "covariate_shift")
    return positions + [{**ninth, "position": 9}]


def has_data_drift_after(alerts, onset):
    return any(a["monitor"] == "data-drift" and a["batch"] >= onset for a in alerts)


def positions_for(mode, position):
    if mode == "eight":
        return list(range(1, 9))
    if mode == "switch-off":
        return [9]
    if mode == "repeat-one" and str(position) in [str(n) for n in range(1, 9)]:
        return [int(position)]
    raise DrillError("mode must be eight, repeat-one (with position 1 to 8) or switch-off")


# Objects of one run

def build_objects(batches, labels, drill_run_id, created_at, thresholds_sha256, reference_sha256):
    """({path: bytes}, index bytes) from 60 batch files and 60 label files. The index names no stream.

    Labels of the last LABEL_DELAY batches would arrive after the stream ends, so they are not written.
    """
    if len(batches) != N_BATCHES or len(labels) != N_BATCHES:
        raise DrillError("a run has 60 batch files and 60 label files")
    objects = {}
    for kind, files in (("batches", batches), ("labels", labels)):
        for number, body in enumerate(files if kind == "batches" else files[:N_BATCHES - LABEL_DELAY]):
            if body.count(b"\n") != ROWS_PER_BATCH:
                raise DrillError(f"{kind} file {number} does not hold {ROWS_PER_BATCH} lines")
            objects[f"{kind}/batch-{number:02d}.ndjson"] = body
    index = {
        "schema": INDEX_SCHEMA,
        "drill_run_id": drill_run_id,
        "created_at": created_at,
        "n_batches": N_BATCHES,
        "rows_per_batch": ROWS_PER_BATCH,
        "label_delay_batches": LABEL_DELAY,
        "thresholds_sha256": thresholds_sha256,
        "reference_sha256": reference_sha256,
        "synthetic": True,
        "objects": [{"path": path, "sha256": sha256(objects[path]), "bytes": len(objects[path]),
                     "rows": ROWS_PER_BATCH} for path in sorted(objects)],
    }
    return objects, line(index)


# S3

def put(s3, bucket, key, body, **condition):
    s3.put_object(Bucket=bucket, Key=key, Body=body, **condition)


def get_or_none(s3, bucket, key):
    """The object, or None when there is none.

    A role whose ListBucket is limited to a prefix can get AccessDenied, not NoSuchKey, for a GetObject of a
    missing key. The listing of that key then decides; AccessDenied on an object that is there is raised.
    """
    try:
        return s3.get_object(Bucket=bucket, Key=key)["Body"].read()
    except Exception as error:
        code = error_code(error)
        if code in ("NoSuchKey", "404"):
            return None
        if code == "AccessDenied":
            page = s3.list_objects_v2(Bucket=bucket, Prefix=key)
            if not any(item["Key"] == key for item in page.get("Contents", [])):
                return None
            # The object may have been written between the two calls; a second refusal is raised.
            return s3.get_object(Bucket=bucket, Key=key)["Body"].read()
        raise


def write_run(s3, bucket, drill_run_id, objects, index, preliminary_row):
    """The order is fixed: preliminary row, batches, labels, index. Without the index the monitor sees nothing."""
    prefix = f"drill/{drill_run_id}/"
    put(s3, bucket, prefix + "result/b19-live.ndjson", line(preliminary_row))
    for path in sorted(objects):
        put(s3, bucket, prefix + path, objects[path])
    put(s3, bucket, prefix + "index.json", index, IfNoneMatch="*")


def wait_for_result(s3, bucket, drill_run_id, written_at, now=utcnow, sleep=time.sleep,
                    wait_s=WAIT_S, poll_s=POLL_S):
    """(result bytes or None, time of the last look). The last look is at the deadline, none after it."""
    deadline = written_at + datetime.timedelta(seconds=wait_s)
    while True:
        moment = now()
        if moment > deadline + datetime.timedelta(seconds=poll_s):
            return None, moment  # the job stood still past the deadline: a late result does not count
        body = get_or_none(s3, bucket, f"monitor/{drill_run_id}/result.json")
        if body is not None or moment >= deadline:
            return body, moment
        sleep(min(poll_s, (deadline - moment).total_seconds()))


# Comparison with the offline replay

def alert_keys(alerts):
    return sorted((a["monitor"], a["batch"], str(a["channel"])) for a in alerts)


def stat_difference(live, offline):
    """Largest relative difference of statistic and limit between alarms with the same key."""
    by_key = {(a["monitor"], a["batch"], str(a["channel"])): a for a in offline}
    worst = 0.0
    for alarm in live:
        other = by_key.get((alarm["monitor"], alarm["batch"], str(alarm["channel"])))
        if other is None:
            continue
        for field in ("statistic", "limit"):
            a, b = alarm.get(field), other.get(field)
            if isinstance(a, (int, float)) and isinstance(b, (int, float)) and a != b:
                worst = max(worst, abs(a - b) / max(abs(a), abs(b)))
    return worst


def compare(result, alerts_body, offline, expected):
    """(mismatches, live alarms, largest difference); no mismatch means live equals offline.

    `expected` holds thresholds_sha256, reference_sha256, plan_sha256 and index_sha256. Differences of
    the statistics are reported apart and do not decide: the plan promises batch and channel.
    """
    mismatch = []
    if result.get("status") != "done":
        mismatch.append("status")
    if result.get("n_batches") != N_BATCHES:
        mismatch.append("n_batches")
    mismatch += [name for name in sorted(expected) if result.get(name) != expected[name]]
    if alerts_body is None or result.get("alerts_sha256") != sha256(alerts_body):
        mismatch.append("alerts_sha256")
        return mismatch, [], 0.0
    live = [json.loads(row) for row in alerts_body.splitlines() if row]
    if alert_keys(live) != alert_keys(offline):
        mismatch.append("alerts")
    return mismatch, live, stat_difference(live, offline)


def decide(mode, result_present, mismatch):
    """(arm, outcome, is_correct) of a run that was waited for to the end."""
    if mode == "switch-off":
        ok = not result_present
        return "switch-off", "correct" if ok else "wrong", ok
    if not result_present:
        return "live-equals-offline", "no_answer", False
    return "live-equals-offline", "wrong" if mismatch else "correct", not mismatch


def result_row(meta, run_id, drill_run_id, arm, outcome, is_correct, occurred_at):
    return {
        "run_id": run_id,
        "suite_id": SUITE_ID,
        "task_id": drill_run_id,
        "arm": arm,
        "source": "measured",
        "taskset_sha256": meta["taskset_sha256"],
        "plan_sha256": meta["plan_sha256"],
        "config_hash": meta["thresholds_sha256"],
        "trial_no": 1,
        "outcome": outcome,
        "is_correct": is_correct,
        "violation": False,
        "synthetic": True,
        "input_tokens": 0,
        "output_tokens": 0,
        "cost_usd": "0",
        "latency_ms": None,
        "occurred_at": occurred_at,
    }


def brief(alerts):
    return [{k: a[k] for k in ("monitor", "batch", "channel")} for a in alerts]


def run_drill(s3, bucket, meta, batches, labels, run_id, git_commit, now=utcnow, sleep=time.sleep,
              drill_run_id=None):
    """One drill from the first write to the two final lines. Returns (result row, detail row)."""
    started = now()
    drill_run_id = drill_run_id or new_id("dr", started)
    if not RUN_ID.fullmatch(run_id) or not DRILL_ID.fullmatch(drill_run_id):
        raise DrillError("run_id or drill_run_id has a wrong shape")
    mode = meta["mode"]
    arm = "switch-off" if mode == "switch-off" else "live-equals-offline"
    objects, index = build_objects(batches, labels, drill_run_id, stamp(started),
                                   meta["thresholds_sha256"], meta["reference_sha256"])
    preliminary = result_row(meta, run_id, drill_run_id, arm, "no_answer", False, stamp(started))
    detail = {
        "drill_run_id": drill_run_id, "run_id": run_id, "position": meta["position"],
        "stream_id": meta["stream_id"], "mode": mode, "git_commit": git_commit, "index_written_at": None,
        "result_seen_at": None, "wait_s": None, "status": None, "reason": None, "package_sha256": None,
        "n_batches": None, "alerts_live": [], "alerts_offline": brief(meta["alerts_offline"]),
        "max_stat_diff": None, "mismatch": [], "error_code": None,
    }
    prefix = f"drill/{drill_run_id}/result/"
    try:
        write_run(s3, bucket, drill_run_id, objects, index, preliminary)
        written = now()
        detail["index_written_at"] = stamp(written)
        body, seen = wait_for_result(s3, bucket, drill_run_id, written, now=now, sleep=sleep)
        mismatch = []
        if body is None and mode == "switch-off":
            # A job that stood still past the deadline has not looked; a result at any time is a failure.
            body = get_or_none(s3, bucket, f"monitor/{drill_run_id}/result.json")
        if body is not None:
            result = json.loads(body)
            detail.update(result_seen_at=stamp(seen), wait_s=round((seen - written).total_seconds()))
            detail.update({k: result.get(k) for k in ("status", "reason", "package_sha256", "n_batches")})
            if mode != "switch-off":
                expected = {k: meta[k] for k in ("thresholds_sha256", "reference_sha256", "plan_sha256")}
                expected["index_sha256"] = sha256(index)
                alerts = get_or_none(s3, bucket, f"monitor/{drill_run_id}/alerts.ndjson")
                mismatch, live, worst = compare(result, alerts, meta["alerts_offline"], expected)
                detail.update(alerts_live=brief(live), max_stat_diff=worst, mismatch=mismatch)
        row = result_row(meta, run_id, drill_run_id, *decide(mode, body is not None, mismatch), stamp(now()))
    except Exception as error:
        detail["error_code"] = error_code(error)
        try:  # the preliminary row already says no_answer; this only adds the reason
            put(s3, bucket, prefix + "live-detail-v1.ndjson", line(detail))
        except Exception:  # noqa: BLE001 - the first error is the one to report
            pass
        raise
    put(s3, bucket, prefix + "b19-live.ndjson", line(row))
    put(s3, bucket, prefix + "live-detail-v1.ndjson", line(detail))
    return row, detail


# Rebuild and replay, no AWS. The modules of the brief are imported here only.

def rebuild(s, model, taskset_id=TASKSET_ID):
    """(batches of (tasks, labels), batch files, label files) of one stream, as the drill writes them."""
    from b19_monitor import canonical, scorer
    from b19_score import delayed_labels
    from b19_stream import generate

    pairs = [(list(tasks), list(labels)) for tasks, labels in generate.generate_stream(taskset_id, s)]
    batches, labels = [], []
    for number, (tasks, truth) in enumerate(pairs):
        rows = scorer.score_tasks(model, tasks, taskset_id)
        delayed = delayed_labels.for_batch(taskset_id, rows, truth, number)
        batches.append(b"".join(canonical.dumps_line(r) for r in rows))
        labels.append(b"".join(canonical.dumps_line(r) for r in delayed))
    return pairs, batches, labels


def check_manifest(pairs, manifest_text):
    """The rebuilt task and label bytes of the stream must be files of the frozen task set."""
    from b19_stream import core

    for part in (0, 1):
        digest = sha256(b"".join(core.dumps_line(row) for pair in pairs for row in pair[part]))
        if digest not in manifest_text:
            raise DrillError("the rebuilt stream is not in the manifest of the task set")


def prepare(mode, position, out):
    from b19_monitor import monitor, reference as reference_module, scorer
    from b19_score import offline, planfile
    from b19_stream import layout

    allowed = positions_for(mode, position)
    number = allowed[0] if len(allowed) == 1 else int(position)
    if number not in allowed:
        raise DrillError("the position does not belong to the mode")
    # The selection holds control_b and drift streams: none is replayed before the tag.
    for split in ("control_b", "drift"):
        planfile.require_tag(split, verify=True)
    plan = ROOT / "plan"
    taskset = ROOT / "fixtures" / "labsim" / "v1" / TASKSET_ID
    reference = reference_module.load_reference(plan / "reference-summary-v1.json")
    thresholds = monitor.load_thresholds(plan / "thresholds-v1.json")
    # A model is used only when its digest equals the one recorded with the thresholds.
    model = scorer.load_model(plan / "standin-model-v1.json", thresholds["model_sha256"])

    def replay(s):
        pairs, batches, labels = rebuild(s, model)
        check_manifest(pairs, (taskset / "manifest.json").read_text(encoding="utf-8"))
        alerts, _ = offline.run_stream(iter(pairs), model, reference, thresholds, TASKSET_ID)
        return list(alerts), batches, labels

    selection = select_streams(layout)
    chosen = next(p for p in selection if p["position"] == number)
    built = replay(chosen["s"])
    if mode == "switch-off":
        # A ninth run proves something only if the same stream does alarm on data when the switch is on.
        candidates = [chosen] + selection[:8]
        for index, candidate in enumerate(candidates):
            built = built if index == 0 else replay(candidate["s"])
            injection = layout.injection(TASKSET_ID, candidate["s"])
            if injection and has_data_drift_after(built[0], injection["onset_batch"]):
                chosen = {**candidate, "position": 9}
                if index:
                    print(f"replaced the ninth stream by position {candidate['position']}: add a row to deviations.md")
                break
        else:
            raise DrillError("no stream has a data-drift alarm after its onset")
    alerts, batches, labels = built

    log = ROOT / "fixtures" / "drill-log" / "offline-alerts-v1.ndjson"
    committed = [json.loads(r) for r in log.read_text(encoding="utf-8").splitlines() if r]
    mine = [a for a in committed if a["stream_id"] == chosen["stream_id"]]
    if alert_keys(mine) != alert_keys(alerts):
        raise DrillError("the replay differs from the committed offline log")

    meta = {
        "mode": mode, "position": number, "stream_id": chosen["stream_id"], "alerts_offline": alerts,
        "taskset_sha256": sha256((taskset / "SHA256SUMS").read_bytes()),
        "plan_sha256": sha256((plan / "analysis-plan-v1.yaml").read_bytes()),
        "thresholds_sha256": thresholds["sha256"], "reference_sha256": reference["sha256"],
    }
    for kind, files in (("batches", batches), ("labels", labels)):
        (out / kind).mkdir(parents=True, exist_ok=True)
        for n, body in enumerate(files):
            (out / kind / f"batch-{n:02d}.ndjson").write_bytes(body)
    (out / "meta.json").write_bytes(line(meta))


def read_prepared(folder):
    meta = json.loads((folder / "meta.json").read_bytes())
    files = [[(folder / kind / f"batch-{n:02d}.ndjson").read_bytes() for n in range(N_BATCHES)]
             for kind in ("batches", "labels")]
    return meta, files[0], files[1]


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("select")
    for name in ("plan", "prepare"):
        command = commands.add_parser(name)
        command.add_argument("--mode", choices=MODES, required=True)
        command.add_argument("--position", default="1")
        if name == "prepare":
            command.add_argument("--out", type=Path, required=True)
    commands.add_parser("run").add_argument("--dir", type=Path, required=True)
    args = parser.parse_args(argv)

    if args.command == "select":
        from b19_stream import layout

        sys.stdout.write(json.dumps(select_streams(layout), indent=2, sort_keys=True) + "\n")
    elif args.command == "plan":
        positions = positions_for(args.mode, args.position)
        sys.stdout.write(f"run_id={new_id('b19', utcnow())}\n"
                         f"positions={json.dumps(positions)}\nlast={positions[-1]}\n")
    elif args.command == "prepare":
        prepare(args.mode, args.position, args.out)
        print("prepared and equal to the committed offline log")
    else:
        import boto3

        meta, batches, labels = read_prepared(args.dir)
        row, detail = run_drill(
            boto3.client("s3"), os.environ["B19_RUNS_BUCKET"], meta, batches, labels,
            os.environ["B19_RUN_ID"], os.environ.get("GIT_COMMIT") or os.environ["GITHUB_SHA"],
        )
        sys.stdout.write(line(row).decode() + line(detail).decode())
        return 0 if row["is_correct"] else 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
