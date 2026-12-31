"""README blocks whose text comes from committed files.

    python -m b19_score.readme_blocks check     exit 1 if a block differs from a rebuild
    python -m b19_score.readme_blocks write     rewrites the blocks

A block is the text between `<!-- b19:NAME:begin -->` and `<!-- b19:NAME:end -->`. Only the names in
BLOCKS are rebuilt; other blocks are written by hand. A missing input file gives a "not measured yet"
block. Nothing is measured here: files are read, and exact intervals of committed counts are computed.
"""

import json
import sys
from pathlib import Path

import yaml

from b19_score import claims_check, live_table, planfile, result_tables
from b19_score.stats import cp_interval

ROOT = Path(__file__).resolve().parents[1]
BLOCKS = ("status", "set", "plan", "calibration", "method1", "method2",
          "table1", "budget", "failures", "cost", "table2", "claims")
STREAM_V1 = "fixtures/labsim/v1/stream-v1"
METHOD_TABLES = "results/detail/method-tables-v1.json"
THRESHOLDS = "plan/thresholds-v1.json"
CALIBRATION = "plan/calibration-v1.json"
TAG_RECORDS = ("validation/plan-tag-v1.json", "plan/plan-tag-v1.json")
MONITORS = planfile.MONITORS
NOT_YET = "not measured yet"


class BlockError(RuntimeError):
    pass


def _json(path):
    return json.loads(path.read_bytes())


def _table(header, rows):
    lines = [header, ["---"] * len(header), *rows]
    return "\n".join("| " + " | ".join(str(cell) for cell in line) + " |" for line in lines)


def _interval(low, high, places):
    return f"{low:.{places}f} to {high:.{places}f}"


def calibration(root):
    """(thresholds, report), or None while one of the two files is missing."""
    thresholds, report = root / THRESHOLDS, root / CALIBRATION
    if not (thresholds.is_file() and report.is_file()):
        return None
    out = _json(thresholds), _json(report)
    if out[1]["thresholds_sha256"] != planfile.file_sha256(thresholds):
        raise BlockError(f"{CALIBRATION} belongs to other thresholds than {THRESHOLDS}")
    return out


def status_block(root):
    done = []
    if (root / STREAM_V1 / "manifest.json").is_file():
        done.append("the frozen set is committed")
    if (root / METHOD_TABLES).is_file():
        done.append("the two method tables are simulated (source `sim`)")
    if calibration(root):
        done.append("the limits are calibrated on `control_a`")
    missing = [] if calibration(root) else ["calibration"]
    if all((root / name).is_file() for name in result_tables.aggregate.RESULTS):
        done.append("`control_b` and the drift streams are scored")
    else:
        missing += ["budget check on `control_b`", "drift scoring"]
    if (root / live_table.RESULTS).is_file():
        done.append("the live drills are compared")
    else:
        missing.append("live drills")
    tagged = any((root / name).is_file() for name in TAG_RECORDS)
    return (f"Status: {'; '.join(done) or 'skeleton'}.\n"
            + (f"Not measured yet: {', '.join(missing)}. " if missing else "")
            + ("A plan tag is recorded." if tagged else "No record of a plan tag is committed."))


def set_block(root):
    folder = root / STREAM_V1
    if not (folder / "manifest.json").is_file():
        return f"Frozen set: {NOT_YET}."
    manifest = _json(folder / "manifest.json")
    dgp = yaml.safe_load((folder / "dgp.yaml").read_text(encoding="utf-8"))
    layout = dgp["layout"]
    per_stream = layout["batch_size"] * layout["stream_batches"]
    splits = []
    for name, rows in manifest["splits"].items():
        streams = "-" if name == "reference" else f"{rows // per_stream:,}"
        splits.append([f"`{name}`", streams, f"{rows:,}"])
    sizes = [[f"`{name}`", dgp["drift_types"][name]["size"], f"`{dgp['drift_types'][name]['size_unit']}`"]
             for name in planfile.DRIFT_TYPES]
    return "\n\n".join((
        f"Frozen set `{manifest['taskset_id']}`: {manifest['n_tasks']:,} synthetic rows, seed {manifest['seed']}, "
        f"batches of {layout['batch_size']} rows, {layout['stream_batches']} batches in a stream. The rows are "
        f"not in Git; their hashes are in [`SHA256SUMS`]({STREAM_V1}/SHA256SUMS).\n"
        f"Task set hash `{manifest['taskset_sha256']}`.",
        _table(["Split", "Streams", "Rows"], splits),
        _table(["Drift type", "Size", "Unit of the size"], sizes),
    ))


def _fixed_by_plan(plan):
    """What CLAUDE.md wants fixed before a run, in the words and numbers of the plan file."""
    cell, budget = plan["cell_failure"], plan["budget"]
    return "\n".join((
        f"- Stopping rule: {plan['stopping_rule']}",
        f"- Live model calls: call cap {plan['call_cap']}.",
        f"- A cell marked expected fails below {cell['min_detected']} of {cell['of']} detected streams. "
        f"{cell['min_detected']} of {cell['of']} excludes a detection probability below "
        f"{plan['detectable_difference']['excluded_below']} (exact, one-sided 95%).",
        f"- Budget of one monitor, both limits: at most {budget['max_alarm_batches']} of {budget['of_batches']:,} "
        f"alarm batches and at most {budget['max_alarm_streams']} of {budget['of_streams']} streams with an alarm.",
        f"- The plan estimates the probability that all three monitors meet the budget at "
        f"{budget['expected_pass_all_three']}. This is a planning calculation from the calibration target, "
        f"not a measurement.",
    ))


def plan_block(root):
    plan_path = root / planfile.PLAN_REL
    plan_text = "not final (the plan file is missing)"
    fixed = ""
    if plan_path.is_file():
        plan = planfile.load_plan(plan_path)
        empty = len(planfile.unfilled(plan))
        plan_text = (f"not final (draft, unfilled fields: {empty})" if empty
                     else f"`{planfile.plan_sha256(plan)}`")
        fixed = "" if empty else "\n\n" + _fixed_by_plan(plan)
    thresholds = root / THRESHOLDS
    thresholds_text = f"`{planfile.file_sha256(thresholds)}`" if thresholds.is_file() else NOT_YET
    found = calibration(root)
    tried = found[1]["configs_tried"] if found else NOT_YET
    tagged = any((root / name).is_file() for name in TAG_RECORDS)
    return (f"Plan hash: {plan_text}.\n"
            f"Thresholds hash: {thresholds_text}.\n"
            f"Tag `{planfile.TAG}`: {'recorded' if tagged else 'no record committed'}.\n"
            f"Number of configurations tried: {tried}." + fixed)


def _limits(monitor, limits):
    if monitor == "data-drift":
        return (f"test {limits['test_limit']} (minus log p), "
                f"CUSUM {limits['cusum_limit']} (k = {limits['cusum_k']})")
    if monitor == "prediction-drift":
        return f"test {limits['test_limit']} (minus log p)"
    return f"CUSUM {limits['cusum_limit']} (p0 = {limits['p0']}, p1 = {limits['p1']})"


def calibration_block(root):
    header = ["Monitor", "Limits", "Alarm batches on `control_a` (exact 95%)", "Streams with an alarm (exact 95%)",
              "Choice of the point"]
    found = calibration(root)
    if not found:
        return _table(header, [[f"`{m}`", *[NOT_YET] * 4] for m in MONITORS])
    thresholds, report = found
    n_batches, n_streams = thresholds["n_batches"], thresholds["n_streams"]
    rows = []
    for monitor in MONITORS:
        result = report["monitors"][monitor]
        k = result["streams_with_alarm"]
        choice = result["selection"] + (", at the edge of the grid" if result["edge"] else "")
        rows.append([f"`{monitor}`", _limits(monitor, thresholds["monitors"][monitor]),
                     f"{result['alarms']} of {n_batches:,} "
                     f"({_interval(*cp_interval(result['alarms'], n_batches), 4)})",
                     f"{k} of {n_streams} ({_interval(*cp_interval(k, n_streams), 3)})", choice])
    return (f"Source `measured`: the detectors ran on the simulated streams of `control_a`. The target was "
            f"{thresholds['target_count']} alarm batches per monitor. These counts were used to set the limits, "
            f"so they are not the budget check.\n\n" + _table(header, rows))


def method1_block(root):
    header = ["Noise (source `sim`)", "Simulated runs", "Mean batches between false alarms (95%)",
              "Alarm within 60 batches (exact 95%)", "Value in the brief"]
    names = {"iid": "independent", "ar1": "lag-1 correlation 0.5"}
    path = root / METHOD_TABLES
    if not path.is_file():
        return _table(header, [[name, *[NOT_YET] * 4] for name in names.values()])
    tables = _json(path)
    rows = [[names[r["row"]], f"{r['runs']:,}",
             f"{r['mean_run_length']:.1f} ({_interval(*r['mean_interval'], 1)})",
             f"{r['alarm_within_60']:,} of {r['runs']:,} ({_interval(*r['alarm_within_60_interval'], 3)})",
             r["given"]] for r in tables["a"]]
    return (f"The simulation estimates a one-sided CUSUM (reference value {tables['k']}, limit {tables['h']:g}).\n\n"
            + _table(header, rows))


def method2_block(root):
    header = ["Baseline (source `sim`)", "Control runs with a false alarm (exact 95%)", "Share in the brief"]
    names = {"known": "known", "ref-2000": "estimated from 2,000 rows", "ref-20000": "estimated from 20,000 rows"}
    path = root / METHOD_TABLES
    if not path.is_file():
        return _table(header, [[name, NOT_YET, NOT_YET] for name in names.values()])
    tables = _json(path)
    rows = [[names[r["row"]], f"{r['alarmed']:,} of {r['runs']:,} ({_interval(*r['interval'], 3)})", r["given"]]
            for r in tables["b"]]
    return (f"The simulation estimates a two-sided CUSUM (reference value {tables['k']}, limit {tables['h']:g}) "
            f"over runs of 30 batches.\n\n" + _table(header, rows))


def table2_block(root):
    text = live_table.report(root)
    return "Live drills: not run. No claim about the deployed monitor." if text == live_table.NOT_MEASURED else text


def claims_block(root):
    if not (root / claims_check.CLAIMS).is_file():
        return f"Acceptance claims: {NOT_YET}."
    statuses = [claim["status"] for claim in claims_check.load(root)]
    counts = ", ".join(f"{statuses.count(status)} {status}" for status in claims_check.STATUSES)
    return (f"Acceptance checks of the brief and of the plan, {len(statuses)} claims in "
            f"[`claims.yaml`]({claims_check.CLAIMS}): {counts}. A check without its evidence is not met.")


def build(root=ROOT):
    """Block name -> text between the markers."""
    root = Path(root)
    builders = (status_block, set_block, plan_block, calibration_block, method1_block, method2_block,
                result_tables.detection_block, result_tables.control_block, result_tables.failures_block,
                result_tables.cost_block, table2_block, claims_block)
    return {name: builder(root) for name, builder in zip(BLOCKS, builders)}


def _span(text, name):
    begin, end = f"<!-- b19:{name}:begin -->\n", f"<!-- b19:{name}:end -->"
    if text.count(begin) != 1 or text.count(end) != 1 or text.index(begin) > text.index(end):
        raise BlockError(f"README.md needs exactly one pair of markers of the block {name}")
    return text.index(begin) + len(begin), text.index(end)


def replace(text, blocks):
    for name, body in blocks.items():
        start, stop = _span(text, name)
        text = text[:start] + body + "\n" + text[stop:]
    return text


def differing(text, blocks):
    out = []
    for name, body in blocks.items():
        start, stop = _span(text, name)
        if text[start:stop] != body + "\n":
            out.append(name)
    return out


def main(argv, root=ROOT) -> int:
    if argv not in (["check"], ["write"]):
        print(__doc__, file=sys.stderr)
        return 2
    path = Path(root) / "README.md"
    try:
        text = path.read_bytes().decode("utf-8")
        blocks = build(root)
        stale = differing(text, blocks)
        if argv == ["write"]:
            path.write_bytes(replace(text, blocks).encode("utf-8"))
            print(f"README.md: {len(stale)} block(s) rewritten")
            return 0
    except (RuntimeError, ValueError) as error:
        print(error, file=sys.stderr)
        return 1
    if stale:
        print(f"README.md differs from a rebuild in: {', '.join(stale)} (command: write)", file=sys.stderr)
        return 1
    print("README.md blocks match the committed files")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
