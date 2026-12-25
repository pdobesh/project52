"""The second table of the README: live drills, from results/b19-live.ndjson alone.

The unit is one drill run. The denominator is always the 8 planned live-equals-offline drills: a missing
drill or one without an answer is not a success. The switch-off run is reported apart. Source
``measured``; nothing here is pooled with the offline results.

    python -m b19_score.live_table      prints the table, or "not measured yet"; writes nothing

One value of run_id is not required: the switch-off drill is a workflow run of its own.
"""

import json
from pathlib import Path

from b19_score import planfile
from b19_score.stats import cp_interval

ROOT = Path(__file__).resolve().parents[1]
RESULTS = "results/b19-live.ndjson"
SUITE = "b19-live"
N_DRILLS = 8
EQUALS, SWITCH_OFF = "live-equals-offline", "switch-off"
MAX_ROWS = {EQUALS: N_DRILLS, SWITCH_OFF: 1}
OUTCOMES = ("correct", "wrong", "no_answer")
NOT_MEASURED = "not measured yet"
NOTE = ("The live drills are too few for rates: they show only that the deployed monitor raises the same "
        "alarms. They are not pooled with the offline results.")


def build(rows, plan_sha256):
    """The figures of the table from the parsed rows; raises ValueError on rows that may not be counted."""
    for row in rows:
        if row["suite_id"] != SUITE or row["source"] != "measured":
            raise ValueError("only measured rows of the suite b19-live belong in this table")
        if row["arm"] not in MAX_ROWS or row["outcome"] not in OUTCOMES:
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
    arms = {arm: [r for r in rows if r["arm"] == arm] for arm in MAX_ROWS}
    for arm, limit in MAX_ROWS.items():
        if len(arms[arm]) > limit:
            raise ValueError(f"more than {limit} rows of {arm}")
    drills = arms[EQUALS]
    correct, wrong, no_answer = (sum(r["outcome"] == o for r in drills) for o in OUTCOMES)
    lower, upper = cp_interval(correct, N_DRILLS)
    return {
        "source": "measured", "unit": "drill run", "plan_sha256": plan_sha256,
        "correct": correct, "of": N_DRILLS, "wrong": wrong, "no_answer": no_answer,
        "missing": N_DRILLS - len(drills), "lower": lower, "upper": upper,
        # An outcome of the ninth run, or None when it has no row.
        "switch_off": arms[SWITCH_OFF][0]["outcome"] if arms[SWITCH_OFF] else None,
    }


def render(table):
    """Markdown. The switch-off row says what the job can see: whether a result object appeared."""
    switch_off = {None: "missing", "correct": "no result object, as required",
                  "wrong": "a result object appeared", "no_answer": "no answer (the job did not finish)"}
    return "\n".join((
        "| Live drill (source `measured`) | Result | Exact 95% interval |",
        "| --- | --- | --- |",
        f"| Live equals offline | {table['correct']} of {table['of']} (different {table['wrong']}, "
        f"no answer {table['no_answer']}, missing {table['missing']}) | "
        f"{table['lower']:.3f} to {table['upper']:.3f} |",
        f"| Switch off (1 run) | {switch_off[table['switch_off']]} | not computed |",
        "",
        NOTE,
    ))


def report(root=ROOT):
    """The text to print. A missing result file is the only case that reads "not measured yet"."""
    root = Path(root)
    path = root / RESULTS
    if not path.exists():
        return NOT_MEASURED
    rows = [json.loads(line) for line in path.read_bytes().splitlines()]
    plan = planfile.load_plan(root / planfile.PLAN_REL)
    return render(build(rows, planfile.plan_sha256(plan)))


def main():
    print(report())


if __name__ == "__main__":
    main()
