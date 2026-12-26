"""Detection and control tables of step 13, built from the three result files alone.

``tables`` reads ``results/b19-control.ndjson``, ``results/b19-drift.ndjson`` and
``results/detail/stream-detail-v1.ndjson``; ``build`` is pure. The unit of every stream figure is the
stream. The bound on alarm batches is a separate figure that assumes independent batches.

    python -m b19_score.aggregate      prints the tables as JSON; writes nothing
"""

import json
from collections import Counter
from pathlib import Path

from b19_score import planfile, score
from b19_score.stats import cp_bound

ROOT = Path(__file__).resolve().parents[1]
RESULTS = ("results/b19-control.ndjson", "results/b19-drift.ndjson",
           "results/detail/stream-detail-v1.ndjson")
N_CONTROL = 30
# Types whose injection record holds a correct channel.
CHANNEL_TYPES = ("covariate_shift", "gradual_ramp", "broken_feature")
BASELINE = "baseline"
BATCH_NOTE = ("The bound on alarm batches assumes independent batches; batches of one stream share "
              "detector state. The bound on alarm streams has the stream as its unit.")
CELL_NOTE = "Each bound holds for one cell; there is no correction for the number of cells."


def _key(row):
    return row["suite_id"], row["task_id"], row["arm"]


def _check(control, drift, details, plan):
    """The three files are complete, agree with each other and belong to this plan."""
    rows = [*control, *drift]
    by_key = {_key(r): r for r in rows}
    if (len(control), len(drift), len(details)) != (150, 600, 750):
        raise ValueError("need 150 control rows, 600 drift rows and 750 detail records")
    if len(by_key) != 750 or {_key(d) for d in details} != set(by_key):
        raise ValueError("duplicate keys, or the detail keys differ from the result keys")
    if ({r["suite_id"] for r in control}, {r["suite_id"] for r in drift}) != (
            {"b19-control"}, {"b19-drift"}):
        raise ValueError("a row is in the file of the other suite")
    for field in ("run_id", "plan_sha256", "config_hash"):
        if len({r[field] for r in rows}) != 1:
            raise ValueError(f"more than one {field} in the result files")
    for field in ("run_id", "plan_sha256"):
        if {d[field] for d in details} != {rows[0][field]}:
            raise ValueError(f"{field} of the detail records differs from the result rows")
    if rows[0]["plan_sha256"] != planfile.plan_sha256(plan):
        raise ValueError("the results belong to another plan")
    for detail in details:
        row = by_key[_key(detail)]
        expected = score.result_row(detail, detail["task_id"], {})
        fields = ("suite_id", "outcome", "is_correct", "violation")
        if any(row[f] != expected[f] for f in fields):
            raise ValueError(f"result row and detail record disagree: {_key(row)}")
    cells = Counter((d["drift_type"], d["arm"]) for d in details)
    wanted = {(None, arm): N_CONTROL for arm in score.ARMS}
    wanted.update({(t, arm): score.PER_TYPE for t in planfile.DRIFT_TYPES for arm in score.ARMS})
    if cells != wanted:
        raise ValueError("need 30 control streams and 20 streams of each type for every arm")


def _control_row(details, arm, drift_details):
    out = {"arm": arm, "baseline": arm not in planfile.MONITORS, **score.control_summary(details)}
    # Positive control of a zero on control_b: the arm can alarm on a stream with injected drift.
    # A count of streams over the six types; it has no bound.
    out["drift_detected"] = sum(d["detected"] for d in drift_details)
    out["drift_of"] = len(drift_details)
    if out["baseline"]:
        out["within_budget"] = None  # baselines are only reported
    # An accuracy alarm cannot occur in the batches without labels.
    out["scorable_batch_upper_bound"] = (
        cp_bound(out["alarm_batches"], out["of_scorable_batches"], side="upper")
        if out["of_scorable_batches"] != out["of_batches"] else None)
    return out


def _channel(summary, drift_type, arm, plan):
    """k of n detected streams; None where no channel is judged."""
    if arm not in score.NAMING_ARMS or drift_type not in CHANNEL_TYPES:
        return None
    group = "monitors" if arm in planfile.MONITORS else "baselines"
    # Decision A: for broken_feature the zero-share channel counts too; the strict count stays beside it.
    broken = drift_type == "broken_feature"
    zero = summary["channel_zero_share"] if broken else 0
    k, n = summary["channel_exact"] + zero, summary["channel_of"]
    # The baselines have no zero-share channel, so their random level stays at one channel.
    return {"correct": k, "of": n, "exact": summary["channel_exact"],
            "lower_bound": cp_bound(k, n, side="lower") if n else None,
            "zero_share": zero if broken else None,
            "chance_correct": 2 if broken and group == "monitors" else 1,
            "chance_of": plan[group][arm]["nameable_channels"]}


def _detection_row(details, drift_type, arm, plan, control):
    summary = score.detection_summary(details)
    baseline = arm not in planfile.MONITORS
    named = Counter(d["named_channel"] for d in details if d["detected"])
    return {
        "drift_type": drift_type, "arm": arm, "baseline": baseline,
        "expectation": BASELINE if baseline else plan["expectation"][drift_type][arm],
        "horizon": score.horizon(drift_type),
        "detected": summary["detected"], "of": summary["of"],
        "lower_bound": summary["lower_bound"], "delay": summary["delay"],
        "channel": _channel(summary, drift_type, arm, plan),
        "named_channels": dict(sorted(named.items())),
        # Never added to the control_b figures, which stand beside them.
        "drift_false_alarm_streams": summary["false_alarm_streams"],
        "control_alarm_batches": control["alarm_batches"],
        "control_of_batches": control["of_batches"],
        "control_batch_upper_bound": control["batch_upper_bound"],
        "control_alarm_streams": control["alarm_streams"],
        "control_of_streams": control["of_streams"],
        "control_stream_upper_bound": control["stream_upper_bound"],
    }


def build(control, drift, details, plan):
    """Tables from the parsed rows of the three files and the analysis plan."""
    _check(control, drift, details, plan)
    cells = {}
    for detail in details:
        cells.setdefault((detail["drift_type"], detail["arm"]), []).append(detail)
    controls = {arm: _control_row(cells[None, arm], arm, [d for t in planfile.DRIFT_TYPES for d in cells[t, arm]])
                for arm in score.ARMS}
    detection = [_detection_row(cells[t, arm], t, arm, plan, controls[arm])
                 for t in planfile.DRIFT_TYPES for arm in score.ARMS]
    failure = plan["cell_failure"]
    failures = [{k: row[k] for k in ("drift_type", "arm", "detected", "of")}
                for row in detection
                if row["expectation"] == failure["applies_to"]
                and row["detected"] < failure["min_detected"]]
    per_monitor = {arm: controls[arm]["within_budget"] for arm in planfile.MONITORS}
    return {
        "run_id": control[0]["run_id"], "plan_sha256": control[0]["plan_sha256"],
        "source": "measured", "unit": "stream",
        "detection": detection, "control": list(controls.values()), "failures": failures,
        "budget": {"per_monitor": per_monitor, "met": all(per_monitor.values())},
        "notes": [CELL_NOTE, BATCH_NOTE],
    }


def _read(path):
    return [json.loads(line) for line in path.read_bytes().splitlines()]


def tables(root=ROOT):
    """``build`` over the files under ``root``; a missing file raises."""
    root = Path(root)
    return build(*(_read(root / name) for name in RESULTS),
                 planfile.load_plan(root / planfile.PLAN_REL))


def main():
    print(json.dumps(tables(), indent=1, sort_keys=True, allow_nan=False))


if __name__ == "__main__":
    main()
