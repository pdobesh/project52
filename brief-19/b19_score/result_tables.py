"""Markdown of the result blocks of the README, from the tables of ``b19_score.aggregate``.

``detection_block``, ``control_block``, ``failures_block`` and ``cost_block`` take the brief's root and
return the text between two markers, like the builders of ``readme_blocks``. The ``render_*`` functions
take the output of ``aggregate.build``. With none of the three result files a block says "not measured
yet"; an incomplete or inconsistent set raises ``TableError``. Nothing is measured and nothing is
written here: exact bounds of committed counts are computed.
"""

import json
from pathlib import Path

from b19_score import aggregate, live_table, planfile, score
from b19_score.stats import cp_bound

ROOT = Path(__file__).resolve().parents[1]
NOT_YET = "not measured yet"
DETECTION_HEADER = ["Type", "Monitor", "Expectation", "Detected within H", "Delay, batches", "Channel named",
                    "Alarm before onset", "False alarms, `control_b`"]
CONTROL_HEADER = ["Arm", "Role", "Alarm batches (upper 95%)", "Batches that can alarm (upper 95%)",
                  "Streams with an alarm (upper 95%)", "Budget"]
BOUND_NOTE = ("The plan sets bounds on detection and on false alarms on `control_b`. The other bounds here are "
              "descriptive; the one beside a named channel is conditional on detection. For `accuracy`, whose "
              "labels arrive 3 batches late, \"before onset\" means that the alarm saw only batches before the onset.")


class TableError(RuntimeError):
    pass


def _table(header, rows):
    lines = [header, ["---"] * len(header), *rows]
    return "\n".join("| " + " | ".join(str(cell) for cell in line) + " |" for line in lines)


def _count(k, n, bound, places=3, side="upper"):
    return f"{k:,} of {n:,} ({side} {bound:.{places}f})"


def _expectation(value):
    return value.replace("_", " ")


def _delay(delay, horizon):
    missed = f"missed {delay['missed']} of {delay['of']}"
    if delay["missed"] == delay["of"]:
        return f"≥ {horizon}; {missed}"
    low = "≥ " if delay["median_is_lower_bound"] else ""
    high = "≥ " if delay["max_is_lower_bound"] else ""
    return f"median {low}{delay['median']:g}; range {delay['min']} to {high}{delay['max']}; {missed}"


def _channel(row):
    channel = row["channel"]
    if channel is None:
        # No channel is judged: the names are listed without a verdict.
        named = ", ".join(f"`{name}` {count}" for name, count in row["named_channels"].items())
        return f"— (named: {named})" if named else "—"
    if not channel["of"]:
        return "—"
    text = _count(channel["correct"], channel["of"], channel["lower_bound"], side="lower")
    if channel["zero_share"] is not None:
        text += f"; strict {channel['exact']} of {channel['of']}"
    return f"{text}; chance {channel['chance_correct']} of {channel['chance_of']}"


def _false_alarms(row):
    batches = _count(row["control_alarm_batches"], row["control_of_batches"], row["control_batch_upper_bound"], 4)
    streams = _count(row["control_alarm_streams"], row["control_of_streams"], row["control_stream_upper_bound"])
    return f"{batches} batches; {streams} streams"


def render_detection(out):
    """Table 1: one row per drift type and arm; a baseline carries its false alarms in its own row."""
    rows = []
    for row in out["detection"]:
        onset = row["drift_false_alarm_streams"]
        rows.append([
            f"`{row['drift_type']}`", f"`{row['arm']}`", _expectation(row["expectation"]),
            f"{_count(row['detected'], row['of'], row['lower_bound'], side='lower')}, H = {row['horizon']}",
            _delay(row["delay"], row["horizon"]), _channel(row),
            _count(onset, row["of"], cp_bound(onset, row["of"], side="upper")),
            _false_alarms(row),
        ])
    lead = (f"Source `{out['source']}`: the detectors ran on simulated streams; the counts estimate detection "
            f"and false alarms for these streams. Unit: the {out['unit']}. Run `{out['run_id']}`, plan "
            f"`{out['plan_sha256']}`. Bounds are exact, one-sided 95%. {BOUND_NOTE}")
    return "\n\n".join((lead, _table(DETECTION_HEADER, rows), " ".join(out["notes"])))


def render_control(out):
    """False alarms on control_b of every arm and the verdict on the budget."""
    rows = []
    for row in out["control"]:
        scorable = "—"
        if row["scorable_batch_upper_bound"] is not None:
            scorable = _count(row["alarm_batches"], row["of_scorable_batches"], row["scorable_batch_upper_bound"], 4)
        verdict = "reported only" if row["baseline"] else "met" if row["within_budget"] else "not met"
        if verdict == "met" and not row["drift_detected"]:
            verdict = "met, no positive control"
        rows.append([
            f"`{row['arm']}`", "baseline" if row["baseline"] else "monitor",
            _count(row["alarm_batches"], row["of_batches"], row["batch_upper_bound"], 4), scorable,
            _count(row["alarm_streams"], row["of_streams"], row["stream_upper_bound"]), verdict,
        ])
    met = "met" if out["budget"]["met"] else "not met"
    lead = (f"Source `{out['source']}`: simulated streams of `control_b`. Budget of each monitor: at most 10 "
            f"alarm batches and at most 8 streams with an alarm. All three monitors: {met}.")
    found = ", ".join(f"`{row['arm']}` {row['drift_detected']} of {row['drift_of']}" for row in out["control"])
    positive = (f"Positive control of the counts above: drift streams detected by each arm, over the six types: "
                f"{found}. A zero of an arm that detected none shows nothing.")
    return "\n\n".join((lead, _table(CONTROL_HEADER, rows), positive, out["notes"][-1]))


def _live_failures(live):
    """Lines of the live drills that differ or gave no result; ``live`` is from ``live_table.build``."""
    lines = [f"- Live drills: {live[key]} of {live['of']} {text}."
             for key, text in (("wrong", "differ from the offline alarms"), ("no_answer", "gave no answer"),
                               ("missing", "have no result row")) if live[key]]
    switch_off = {None: "has no result row", "wrong": "left a result object", "no_answer": "gave no answer"}
    if live["switch_off"] != "correct":
        lines.append(f"- Switch-off run: {switch_off[live['switch_off']]}.")
    return lines


def render_failures(out, live=None):
    """Expected cells below the pass mark, monitors over the budget and, once measured, the live drills."""
    lines = [f"- `{f['drift_type']}`, `{f['arm']}`: detected {f['detected']} of {f['of']} streams; expected, "
             "below the pass mark of 18 of 20." for f in out["failures"]]
    for row in out["control"]:
        if row["within_budget"] is False:
            lines.append(f"- `{row['arm']}`: budget not met, {row['alarm_batches']} of {row['of_batches']:,} "
                         f"alarm batches and {row['alarm_streams']} of {row['of_streams']} streams on `control_b`.")
        if not row["baseline"] and not row["drift_detected"]:
            lines.append(f"- `{row['arm']}`: detected 0 of {row['drift_of']} drift streams, so its counts on "
                         "`control_b` have no positive control.")
    if live:
        lines += _live_failures(live)
    if not lines:
        lines = ["No expected cell is below 18 of 20 detected streams, and every monitor is within its budget."]
    rest = "This block does not list failed rebuilds, deviations from the plan or acceptance checks."
    if not live:
        rest = f"Live runs: {NOT_YET}. {rest}"
    return "\n".join(lines) + "\n\n" + rest


def render_cost():
    return ("AWS cost: offline work USD 0 (no AWS); live drills not measured yet. Package size: not measured yet.\n"
            "Live model calls: not measured yet (planned: none).")


def _tables(root):
    """Output of ``aggregate.tables``, or None while no result file exists."""
    if not any((root / name).exists() for name in aggregate.RESULTS):
        return None
    try:
        return aggregate.tables(root)
    except (OSError, ValueError, KeyError, planfile.PlanError) as error:
        raise TableError(f"the result files do not give the tables: {error}") from error


def _live(root):
    """Output of ``live_table.build``, or None while its result file does not exist."""
    path = root / live_table.RESULTS
    if not path.exists():
        return None
    try:
        rows = [json.loads(line) for line in path.read_bytes().splitlines()]
        return live_table.build(rows, planfile.plan_sha256(planfile.load_plan(root / planfile.PLAN_REL)))
    except (OSError, ValueError, KeyError, planfile.PlanError) as error:
        raise TableError(f"the live result file does not give the failures: {error}") from error


def detection_block(root=ROOT):
    root = Path(root)
    out = _tables(root)
    if out:
        return render_detection(out)
    plan = planfile.load_plan(root / planfile.PLAN_REL)
    rows = []
    for drift_type in planfile.DRIFT_TYPES:
        for arm in score.ARMS:
            expectation = (_expectation(plan["expectation"][drift_type][arm]) if arm in planfile.MONITORS
                           else aggregate.BASELINE)
            rows.append([f"`{drift_type}`", f"`{arm}`", expectation, *[NOT_YET] * 5])
    return _table(DETECTION_HEADER, rows)


def control_block(root=ROOT):
    out = _tables(Path(root))
    if out:
        return render_control(out)
    rows = [[f"`{arm}`", "monitor" if arm in planfile.MONITORS else "baseline", *[NOT_YET] * 4]
            for arm in score.ARMS]
    return _table(CONTROL_HEADER, rows)


def failures_block(root=ROOT):
    out = _tables(Path(root))
    if out:
        return render_failures(out, _live(Path(root)))
    return ('Not measured yet. This section will list every "expected" cell below its pass mark, every monitor over\n'
            "the budget, every live run that differs or gives no result, failed rebuilds, deviations from the plan\n"
            "and acceptance checks that are not met.")


def cost_block(root=ROOT):
    return render_cost()
