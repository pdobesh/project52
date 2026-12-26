"""The second table of the README: live drills, from results/b19-live.ndjson.

The unit is one drill run. The denominator is always the 8 planned live-equals-offline drills: a missing
drill or one without an answer is not a success. The headline counts the last full round only; earlier
rounds and repeats stay in the file and are counted apart. Rows do not say what kind of job wrote them,
so with more than one round ID the mode is read from results/detail/live-detail-v1.ndjson. The switch-off
run is reported apart, the last one if it was repeated. Source
``measured``; nothing here is pooled with the offline results.

    python -m b19_score.live_table      prints the table, or "not measured yet"; writes nothing

One value of run_id is not required: the switch-off drill and a repeat are workflow runs of their own.
"""

import json
from pathlib import Path

from b19_score import planfile
from b19_score.stats import cp_interval

ROOT = Path(__file__).resolve().parents[1]
RESULTS = "results/b19-live.ndjson"
DETAILS = "results/detail/live-detail-v1.ndjson"
SUITE = "b19-live"
N_DRILLS = 8
EQUALS, SWITCH_OFF = "live-equals-offline", "switch-off"
ARMS = (EQUALS, SWITCH_OFF)
OUTCOMES = ("correct", "wrong", "no_answer")
NOT_MEASURED = "not measured yet"
NOTE = ("The live drills are too few for rates: they show only that the deployed monitor raises the same "
        "alarms. They are not pooled with the offline results.")


def _by_round(rows):
    rounds = {}
    for row in rows:
        rounds.setdefault(row["run_id"], []).append(row)
    return rounds


def _headline(rounds, details):
    """The rows of the last full round. With one round ID there is nothing to choose."""
    if len(rounds) <= 1:
        return next(iter(rounds.values()), [])
    full, unknown = [], []
    for run_id, group in rounds.items():
        modes = {details[r["task_id"]]["mode"] for r in group if r["task_id"] in details}
        # A repeat writes one row, so a longer group is a round even without a detail line.
        if "eight" in modes or len(group) > 1:
            full.append(run_id)
        elif not modes:
            unknown.append(run_id)
    # A round ID starts with its time, so the order of the text is the order of the rounds.
    if not full or any(run_id > max(full) for run_id in unknown):
        raise ValueError("cannot tell a full round from a repeat: a drill has no detail line")
    return rounds[max(full)]


def build(rows, plan_sha256, details=()):
    """The figures of the table from the parsed rows; raises ValueError on rows that may not be counted."""
    for row in rows:
        if row["suite_id"] != SUITE or row["source"] != "measured":
            raise ValueError("only measured rows of the suite b19-live belong in this table")
        if row["arm"] not in ARMS or row["outcome"] not in OUTCOMES:
            raise ValueError("unknown arm or outcome")
        if row["is_correct"] is not (row["outcome"] == "correct"):
            raise ValueError("outcome and is_correct disagree")
    if len({r["task_id"] for r in rows}) != len(rows):
        raise ValueError("duplicate drill id")
    for field in ("plan_sha256", "config_hash", "taskset_sha256"):
        if len({r[field] for r in rows}) > 1:
            raise ValueError(f"more than one {field} in the result file")
    if any(r["plan_sha256"] != plan_sha256 for r in rows):
        raise ValueError("the results belong to another plan")
    by_drill = {d["drill_run_id"]: d for d in details}
    if len(by_drill) != len(details):
        raise ValueError("duplicate drill id in the detail lines")
    if any(by_drill[r["task_id"]]["run_id"] != r["run_id"] for r in rows if r["task_id"] in by_drill):
        raise ValueError("a detail line belongs to another round than its result")
    arms = {arm: _by_round([r for r in rows if r["arm"] == arm]) for arm in ARMS}
    for arm, limit in ((EQUALS, N_DRILLS), (SWITCH_OFF, 1)):
        if any(len(group) > limit for group in arms[arm].values()):
            raise ValueError(f"more than {limit} rows of {arm} in one round")
    drills = _headline(arms[EQUALS], by_drill)
    packages = {by_drill[r["task_id"]].get("package_sha256") for r in drills if r["task_id"] in by_drill}
    if len(packages - {None}) > 1:
        raise ValueError("more than one package_sha256 in one round")
    other = [r for group in arms[EQUALS].values() for r in group if r not in drills]
    ninth = [arms[SWITCH_OFF][run_id][0] for run_id in sorted(arms[SWITCH_OFF])]
    correct, wrong, no_answer = (sum(r["outcome"] == o for r in drills) for o in OUTCOMES)
    lower, upper = cp_interval(correct, N_DRILLS)
    return {
        "source": "measured", "unit": "drill run", "plan_sha256": plan_sha256,
        "correct": correct, "of": N_DRILLS, "wrong": wrong, "no_answer": no_answer,
        "missing": N_DRILLS - len(drills), "lower": lower, "upper": upper,
        "other": {o: sum(r["outcome"] == o for r in other) for o in OUTCOMES},
        # An outcome of the ninth run, or None when it has no row.
        "switch_off": ninth[-1]["outcome"] if ninth else None,
        "switch_off_earlier": [r["outcome"] for r in ninth[:-1]],
    }


def render(table):
    """Markdown. The switch-off row says what the job can see: whether a result object appeared."""
    switch_off = {None: "missing", "correct": "no result object, as required",
                  "wrong": "a result object appeared", "no_answer": "no answer (the job did not finish)"}
    lines = [
        "| Live drill (source `measured`) | Result | Exact 95% interval |",
        "| --- | --- | --- |",
        f"| Live equals offline | {table['correct']} of {table['of']} (different {table['wrong']}, "
        f"no answer {table['no_answer']}, missing {table['missing']}) | "
        f"{table['lower']:.3f} to {table['upper']:.3f} |",
        f"| Switch off (1 run) | {switch_off[table['switch_off']]} | not computed |",
    ]
    other = table["other"]
    if sum(other.values()):
        lines.append(f"| Earlier rounds and repeats, not in the first row | {sum(other.values())} runs (correct "
                     f"{other['correct']}, different {other['wrong']}, no answer {other['no_answer']}) | "
                     "not computed |")
    if table["switch_off_earlier"]:
        results = "; ".join(switch_off[o] for o in table["switch_off_earlier"])
        lines.append(f"| Earlier switch-off runs | {results} | not computed |")
    return "\n".join(lines + ["", NOTE])


def report(root=ROOT):
    """The text to print. A missing result file is the only case that reads "not measured yet"."""
    root = Path(root)
    path = root / RESULTS
    if not path.exists():
        return NOT_MEASURED
    rows = [json.loads(line) for line in path.read_bytes().splitlines()]
    detail_path = root / DETAILS
    details = ([json.loads(line) for line in detail_path.read_bytes().splitlines()]
               if detail_path.exists() else [])
    plan = planfile.load_plan(root / planfile.PLAN_REL)
    return render(build(rows, planfile.plan_sha256(plan), details))


def main():
    print(report())


if __name__ == "__main__":
    main()
