"""Scores alarms of control_b and drift streams (step 13).

``score_stream`` is pure: alarms of one arm and the injection record give the result.
``run`` replays control_b and drift of stream-v1. It does nothing unless
``b19_score.planfile.require_tag()`` accepts the plan tag for both splits. Before it writes, it also
checks that code, plan and set equal ``HEAD``, that the set is the one of the plan, that the
monitors still give the control_a alarm counts of the calibration and that every replayed stream has
the bytes of the frozen set. ``--verify`` recomputes and compares; it writes nothing.

A batch t alarm draws on batch e = t - L (L = 3 for accuracy, else 0). It is false when
e < onset (every alarm of a control stream) and a detection when e >= onset and
d = t - onset + 1 <= H.
"""

import hashlib
import importlib
import json
import os
import subprocess
from datetime import datetime, timezone
from pathlib import Path

from b19_score.stats import cp_bound

ROOT = Path(__file__).resolve().parents[1]
TASKSET_ID = "stream-v1"
RESULT_FILES = {"control_b": "b19-control.ndjson", "drift": "b19-drift.ndjson"}
N_STREAMS = 180  # every stream of stream-v1; control_b and drift are 150 of them
ARMS = ("data-drift", "prediction-drift", "accuracy", "static-limit", "psi")
NAMING_ARMS = ("data-drift", "static-limit", "psi")
N_BATCHES = 60
ACCURACY_LAG = 3


def require_tag_for(splits, root=ROOT, verify=False):
    """plan_sha256 from ``planfile.require_tag`` for every split; None for control_a alone.

    A missing planfile module or a failed check raises: nothing is scored.
    """
    unknown = set(splits) - {"control_a", *RESULT_FILES}
    if unknown:
        raise ValueError(f"unknown splits: {sorted(unknown)}")
    gated = [split for split in RESULT_FILES if split in splits]
    if not gated:
        return None
    planfile = importlib.import_module("b19_score.planfile")
    extra = {"verify": True} if verify else {}
    digests = {planfile.require_tag(split, root=Path(root), **extra) for split in gated}
    return digests.pop()


def horizon(drift_type):
    return 15 if drift_type == "gradual_ramp" else 5


def score_stream(alarms, arm, injection=None):
    """Result of one arm on one stream; ``injection`` is None for a control stream."""
    if arm not in ARMS:
        raise ValueError(f"unknown arm: {arm}")
    details = {a["batch"]: a.get("detail_feature") for a in alarms}
    alarms = sorted(({"batch": a["batch"], "channel": a["channel"]} for a in alarms),
                    key=lambda a: a["batch"])
    batches = [a["batch"] for a in alarms]
    if len(set(batches)) != len(batches) or any(not 0 <= b < N_BATCHES for b in batches):
        raise ValueError("at most one alarm per batch, batches 0..59")
    lag = ACCURACY_LAG if arm == "accuracy" else 0
    out = {"arm": arm, "alarms": alarms, "n_batches": N_BATCHES, "n_scorable": N_BATCHES - lag,
           "n_alarms": len(alarms)}
    onset = injection["onset_batch"] if injection else None
    false = [b for b in batches if onset is None or b - lag < onset]
    out.update(n_false_alarms=len(false), first_false_batch=false[0] if false else None)
    if injection is None:
        out.update(dict.fromkeys(
            ("drift_type", "onset_batch", "true_channel", "horizon", "first_valid_batch",
             "detected", "delay_batches", "delay_censored", "delay_labelled_batches",
             "named_channel", "channel_match")))
        return out
    limit = horizon(injection["type"])
    valid = next((a for a in alarms if a["batch"] - lag >= onset), None)
    detected = valid is not None and valid["batch"] - onset + 1 <= limit
    delay = valid["batch"] - onset + 1 if detected else limit
    named = valid["channel"] if detected else None
    truth = injection.get("channel")
    match = None
    if detected and truth is not None and arm in NAMING_ARMS:
        if named == truth:
            match = "exact"
        elif (injection["type"] == "broken_feature" and named == "zero_or_missing"
              and details[valid["batch"]] == truth):
            match = "zero-share"
        else:
            match = "other"
    out.update(drift_type=injection["type"], onset_batch=onset, true_channel=truth, horizon=limit,
               first_valid_batch=valid["batch"] if valid else None, detected=detected,
               delay_batches=delay, delay_censored=not detected,
               delay_labelled_batches=delay - lag if lag else None,
               named_channel=named, channel_match=match)
    return out


def result_row(detail, task_id, common):
    """One eval-result-v1 line; ``common`` holds the run-wide fields."""
    control = detail["drift_type"] is None
    correct = detail["n_alarms"] == 0 if control else detail["detected"]
    violation = detail["n_alarms"] > 0 if control else detail["n_false_alarms"] > 0
    return {**common, "suite_id": "b19-control" if control else "b19-drift", "task_id": task_id,
            "arm": detail["arm"], "source": "measured", "trial_no": 1,
            "outcome": "correct" if correct else "wrong", "is_correct": correct,
            "violation": violation, "synthetic": True, "input_tokens": 0, "output_tokens": 0,
            "cost_usd": "0.000000", "latency_ms": None}


def censored_median(delays):
    """Median and range of (delay, censored) pairs; a censored value sorts after a detected one."""
    values = sorted((int(d), bool(c)) for d, c in delays)
    n = len(values)
    if n == 0:
        raise ValueError("no delays")
    low, high = values[(n - 1) // 2], values[n // 2]
    median = (low[0] + high[0]) / 2
    top = max(values)
    any_censored = any(c for _, c in values)
    return {"median": median, "median_is_lower_bound": high[1],
            "min": values[0][0], "max": top[0], "max_is_lower_bound": any_censored,
            "missed": sum(c for _, c in values), "of": n}


def detection_summary(details):
    """One drift type and arm; the unit is the stream."""
    if not details or len({(d["drift_type"], d["arm"]) for d in details}) != 1:
        raise ValueError("need the streams of exactly one drift type and arm")
    k, n = sum(d["detected"] for d in details), len(details)
    return {"detected": k, "of": n, "lower_bound": cp_bound(k, n, side="lower"),
            "delay": censored_median((d["delay_batches"], d["delay_censored"]) for d in details),
            "false_alarm_streams": sum(d["n_false_alarms"] > 0 for d in details),
            "channel_exact": sum(d["channel_match"] == "exact" for d in details),
            "channel_zero_share": sum(d["channel_match"] == "zero-share" for d in details),
            "channel_of": sum(d["channel_match"] is not None for d in details)}


def control_summary(details):
    """One arm over the control streams: alarm batches and alarm streams."""
    if not details or len({d["arm"] for d in details}) != 1 or any(d["drift_type"] for d in details):
        raise ValueError("need control streams of exactly one arm")
    x = sum(d["n_alarms"] for d in details)
    batches = sum(d["n_batches"] for d in details)
    scorable = sum(d["n_scorable"] for d in details)
    k, n = sum(d["n_alarms"] > 0 for d in details), len(details)
    return {"alarm_batches": x, "of_batches": batches, "of_scorable_batches": scorable,
            "batch_upper_bound": cp_bound(x, batches, side="upper"),
            "alarm_streams": k, "of_streams": n,
            "stream_upper_bound": cp_bound(k, n, side="upper"),
            "within_budget": (x <= 10 and k <= 8) if n == 30 else None}


CODE_AND_INPUTS = ("b19_stream", "b19_monitor", "b19_score", "plan", "fixtures")
DRIFT_TYPES = 6
PER_TYPE = 20


def check_clean_tree(root):
    """Code, plan and set equal HEAD: the commit in the run log is the code that ran."""
    changed = subprocess.run(
        ["git", "status", "--porcelain", "--untracked-files=all", "--", *CODE_AND_INPUTS],
        cwd=root, check=True, capture_output=True, text=True).stdout.strip()
    if changed:
        raise ValueError("code, plan or set differ from HEAD; commit them first")


def check_set(folder, taskset_sha256):
    """The frozen set is the one of the plan; returns path -> SHA-256 of its files."""
    sums = (folder / "SHA256SUMS").read_bytes()
    if hashlib.sha256(sums).hexdigest() != taskset_sha256:
        raise ValueError("SHA256SUMS differs from the task set of the plan")
    listed = {}
    for line in sums.decode("utf-8").splitlines():
        digest, name = line.split(None, 1)
        listed[name.lstrip("*")] = digest
    raw = (folder / "injections.ndjson").read_bytes()
    if hashlib.sha256(raw).hexdigest() != listed.get("injections.ndjson"):
        raise ValueError("injections.ndjson differs from SHA256SUMS")
    injections = [json.loads(line) for line in raw.splitlines()]
    types = [row["type"] for row in injections]
    if (len(types) != DRIFT_TYPES * PER_TYPE or len(set(types)) != DRIFT_TYPES
            or any(types.count(t) != PER_TYPE for t in set(types))):
        raise ValueError("the injection record is not 20 streams of each of the 6 types")
    return listed


def check_stream_bytes(batches, task_id, listed):
    """The replayed rows are the rows of the frozen set."""
    from b19_stream import generate

    for kind, part, to_bytes in (("tasks", 0, generate.task_bytes), ("labels", 1, generate.label_bytes)):
        data = b"".join(to_bytes(batch[part]) for batch in batches)
        if hashlib.sha256(data).hexdigest() != listed.get(f"data/{task_id}.{kind}.ndjson"):
            raise ValueError(f"a replayed stream differs from the frozen set ({kind})")


def check_control_a(replays, calibration):
    """Alarm counts per monitor on control_a equal the counts of the calibration."""
    for monitor_name, row in calibration["monitors"].items():
        found = sum(len(by_arm[monitor_name]) for by_arm in replays)
        if found != row["alarms"]:
            raise ValueError(f"{monitor_name}: {found} alarm batches on control_a, "
                             f"the calibration has {row['alarms']}")


def _replay(taskset_id, s, model, reference, thresholds, listed=None):
    """Alarms of all five arms for stream s, keyed by arm."""
    from b19_monitor import baselines, scorer
    from b19_score import offline
    from b19_stream import generate

    from b19_stream import layout

    batches = list(generate.generate_stream(taskset_id, s))
    if listed is not None:
        check_stream_bytes(batches, layout.stream_id(taskset_id, s), listed)
    alarms, _ = offline.run_stream(iter(batches), model, reference, thresholds, taskset_id)
    alarms = list(alarms)
    for batch_no, (tasks, _labels) in enumerate(batches):
        rows = scorer.score_tasks(model, tasks, taskset_id)
        alarms += baselines.process_baselines(batch_no, rows, thresholds, reference)
    by_arm = {arm: [] for arm in ARMS}
    for alarm in alarms:
        by_arm[alarm["monitor"]].append(alarm)
    return by_arm


def _lines(rows):
    return b"".join(
        (json.dumps(r, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n").encode()
        for r in rows)


def _now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _inputs(root):
    from b19_monitor import monitor, reference as reference_mod, scorer

    plan_dir = root / "plan"
    plan = importlib.import_module("b19_score.planfile").load_plan(plan_dir / "analysis-plan-v1.yaml")
    thresholds = monitor.load_thresholds(plan_dir / "thresholds-v1.json")
    # A model is used only when its digest equals the one recorded with the thresholds.
    model = scorer.load_model(plan_dir / "standin-model-v1.json", thresholds["model_sha256"])
    reference = reference_mod.load_reference(plan_dir / "reference-summary-v1.json")
    return plan["taskset"]["taskset_sha256"], model, reference, thresholds


def _compute(root, common, plan_sha256, taskset_sha256, model, reference, thresholds):
    """The 150 control rows, 600 drift rows and 750 detail records, sorted; writes nothing."""
    from b19_stream import layout

    taskset_id = TASKSET_ID
    listed = check_set(root / "fixtures" / "labsim" / "v1" / taskset_id, taskset_sha256)
    calibration = json.loads((root / "plan" / "calibration-v1.json").read_bytes())
    splits = [(s, layout.split_of(s)) for s in range(N_STREAMS)]
    check_control_a([_replay(taskset_id, s, model, reference, thresholds, listed)
                     for s, split in splits if split == "control_a"], calibration)
    # Alarms of every stream come first; the injections are read only afterwards.
    replayed = [(s, split, _replay(taskset_id, s, model, reference, thresholds, listed))
                for s, split in splits if split in RESULT_FILES]
    rows, details = [], []
    for s, split, by_arm in replayed:
        task_id = layout.stream_id(taskset_id, s)
        injection = layout.injection(taskset_id, s) if split == "drift" else None
        for arm in ARMS:
            detail = score_stream(by_arm[arm], arm, injection)
            rows.append(result_row(detail, task_id, common))
            details.append({**detail, "schema": "stream-detail/v1", "run_id": common["run_id"],
                            "suite_id": rows[-1]["suite_id"], "task_id": task_id,
                            "split": split, "plan_sha256": plan_sha256})
    order = lambda r: (r["suite_id"], r["task_id"], r["arm"])
    rows.sort(key=order)
    details.sort(key=order)
    control = [r for r in rows if r["suite_id"] == "b19-control"]
    drift = [r for r in rows if r["suite_id"] == "b19-drift"]
    if (len(control), len(drift), len({order(r) for r in rows})) != (150, 600, 750):
        raise ValueError("incomplete results: nothing written")
    schema = root / "contracts" / "stream-detail-v1.schema.json"
    if schema.is_file():
        import jsonschema

        validator = jsonschema.Draft202012Validator(json.loads(schema.read_bytes()))
        for record in details:
            validator.validate(record)
    return control, drift, details


def _targets(results):
    return [results / "b19-control.ndjson", results / "b19-drift.ndjson",
            results / "detail" / "stream-detail-v1.ndjson"]


def _common(run_id, plan_sha256, taskset_sha256, thresholds, started):
    return {"run_id": run_id, "plan_sha256": plan_sha256, "taskset_sha256": taskset_sha256,
            "config_hash": thresholds["sha256"], "occurred_at": started}


def verify(root=ROOT):
    """Recompute everything and compare with the result files, except run_id and occurred_at."""
    root = Path(root)
    plan_sha256 = require_tag_for(RESULT_FILES, root, verify=True)
    taskset_sha256, model, reference, thresholds = _inputs(root)
    common = _common("verify", plan_sha256, taskset_sha256, thresholds, _now())
    found = _compute(root, common, plan_sha256, taskset_sha256, model, reference, thresholds)
    for target, computed in zip(_targets(root / "results"), found):
        written = [json.loads(line) for line in target.read_bytes().splitlines()]
        strip = lambda r: {k: v for k, v in r.items() if k not in ("run_id", "occurred_at")}
        if [strip(r) for r in written] != [strip(r) for r in computed]:
            raise ValueError(f"{target.name} differs from the recomputed result")
    return "the result files equal the recomputed results"


def run(root=ROOT):
    """Scores control_b and drift once and writes the three result files; never overwrites."""
    root = Path(root)
    plan_sha256 = require_tag_for(RESULT_FILES, root)
    results = root / "results"
    targets = _targets(results)
    if any(t.exists() for t in targets):
        raise FileExistsError("result files exist: a split is scored once")
    check_clean_tree(root)
    taskset_sha256, model, reference, thresholds = _inputs(root)

    started = _now()

    def git(*args):
        return subprocess.run(["git", *args], cwd=root, check=True,
                              capture_output=True, text=True).stdout.strip()

    commit = git("rev-parse", "HEAD")
    tag_commit = git("rev-parse", "refs/tags/plan-b19-v1^{commit}")
    key = "/".join([plan_sha256, taskset_sha256, thresholds["sha256"], commit])
    run_id = (f"b19-{started.replace('-', '').replace(':', '')}-"
              f"{hashlib.sha256(key.encode()).hexdigest()[:8]}")
    common = _common(run_id, plan_sha256, taskset_sha256, thresholds, started)
    attempts = results / "detail" / "scoring-runs-v1.ndjson"
    attempts.parent.mkdir(parents=True, exist_ok=True)

    def log(status, **extra):
        with attempts.open("ab") as fh:
            fh.write(_lines([{"run_id": run_id, "started_at": started, "status": status,
                              "git_commit": commit, "tag_commit": tag_commit,
                              "plan_sha256": plan_sha256, "config_hash": thresholds["sha256"], **extra}]))

    log("started")
    try:
        found = _compute(root, common, plan_sha256, taskset_sha256, model, reference, thresholds)
        temps = [t.with_name(t.name + ".tmp") for t in targets]
        for temp, content in zip(temps, found):
            temp.write_bytes(_lines(content))
        for temp, target in zip(temps, targets):
            os.link(temp, target)  # fails if the target exists
            temp.unlink()
    except BaseException as error:
        log("failed", ended_at=_now(), error_code=type(error).__name__)
        raise
    log("finished", ended_at=_now())
    return run_id


def main():
    import argparse

    parser = argparse.ArgumentParser(description="Score control_b and drift once.")
    parser.add_argument("--verify", action="store_true", help="recompute and compare; write nothing")
    print(verify() if parser.parse_args().verify else run())


if __name__ == "__main__":
    main()
