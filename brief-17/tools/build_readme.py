"""Writes the result sections of README.md from the files in results/. No number is typed by hand.

    python tools/build_readme.py

A missing file gives "Not run.", never a number. Inputs under results/:
    b17-scoreboard-offline.ndjson, b17-scoreboard.ndjson        eval-result-v1
    detail/b17-scoreboard-offline-partial.ndjson                the same, an arm without a score on a set
    detail/b17-cascade.json    {"escalated": {<taskset_sha256>: [task_id, ...]}, "random_deferral": {...}}
                               written by tools/score_offline.py, as the offline rows are
    detail/b17-leakage.json    {"model", "rows": [{"split", "correct", "n"}]}, by tools/leakage.py
    detail/b17-drill.json      {"runs": [{fault, stopped_at (gate|alarm|canary|none), seconds_to_alarm,
                                          seconds_alarm_to_alias, bad_version_requests}]}
                               written by tools/write_drill_results.py, as release and rebuild are
                               (b17-cost.json by tools/cost.py)
    detail/b17-release.json    {"approval_to_full_weight_s"}
    detail/b17-rebuild.json    {"equal", "builds"}
    detail/b17-cost.json       {"usd_per_release", "usd_per_idle_day"}
"""
import json
import statistics
import sys
from math import ceil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for extra in (ROOT, ROOT / "plan", ROOT.parent / "brief-16"):
    sys.path.append(str(extra))

import planfile  # noqa: E402

from b17_stats import cp_interval, mcnemar_exact_p  # noqa: E402
from evals import grading  # noqa: E402
from evalstats import detectable_difference, noninferiority_bound  # noqa: E402

NOT_RUN = "Not run."
ARMS = ("majority", "rules", "model", "llm", "cascade")
FAULTS = ("silently_worse", "slow", "fails_on_unknown_service")


def _json(path):
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else None


def _rows(path):
    if not path.is_file():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def _table(head, lines):
    return "\n".join(["|" + "|".join(head) + "|", "|" + "---|" * len(head)]
                     + ["|" + "|".join(line) + "|" for line in lines])


def _spread(values):
    if not values:
        return "none"
    return f"{statistics.median(values):g} ({min(values):g} to {max(values):g})"


def _exact(k, n) -> str:
    low, high = cp_interval(k, n, 0.95)
    return f"`cp_interval` {low:.3f} to {high:.3f}"


def paired_points(differences) -> str:
    """95 % t interval of the mean paired difference over tasks, in points."""
    low = noninferiority_bound(differences, 0.975)
    high = -noninferiority_bound([-d for d in differences], 0.975)
    return f"95 % t interval {100 * low:+.1f} to {100 * high:+.1f} points"


def detectable_line(plan) -> str:
    """The README bullet on detectable differences; the numbers must equal those of the plan."""
    scoreboard_plan = plan["scoreboard"]["detectable_difference_points"]
    found = {n: [detectable_difference(n, share) for share in (0.2, 0.3, 0.4)] for n in (1000, 200)}
    if any(found[n] != scoreboard_plan[f"n_{n}"] for n in found):
        raise ValueError(f"detectable differences differ from the plan: {found}")
    return ("- Detectable difference (calculated, not measured; power 0.80; share of discordant tasks 0.2 to 0.4):\n"
            f"  {found[1000][0]} to {found[1000][-1]} points on 1,000 tasks and {found[200][0]} to {found[200][-1]}"
            " points on 200 tasks. A smaller difference is not\n  interpreted.")


def replace_detectable(text, plan) -> str:
    start = text.index("- Detectable difference")
    end = text.index("\n- ", start + 1)
    return text[:start] + detectable_line(plan) + text[end:]


def stopped_drills(results) -> str:
    found = [_json(p) for p in sorted((results / "detail").glob("b17-drill-stopped-*.json"))]
    return "".join(f"\n\nStopped drill `{d['run_id']}`, not in the table: {d['finished']} of {d['scheduled']}"
                   f" runs have a result, {d['wrong']} of them wrong." for d in found)


def release_table(results) -> str:
    drill = _json(results / "detail" / "b17-drill.json")
    if not drill:
        return NOT_RUN + stopped_drills(results)
    lines, planted = [], 0
    for fault in FAULTS:
        runs = [r for r in drill["runs"] if r["fault"] == fault]
        planted += len(runs)
        alarm = [r for r in runs if r["stopped_at"] == "alarm"]
        lines.append([
            fault.replace("_", " "),
            str(len(runs)),
            str(sum(r["stopped_at"] == "gate" for r in runs)),
            str(len(alarm)),
            str(sum(r["stopped_at"] == "none" for r in runs)),
            _spread([r["seconds_to_alarm"] for r in alarm if r["seconds_to_alarm"] is not None]),
            _spread([r["seconds_alarm_to_alias"] for r in alarm if r["seconds_alarm_to_alias"] is not None]),
            str(sum(r["bad_version_requests"] for r in runs)),
        ])
    head = ["Planted fault", "Runs", "Stopped at the gate", "Rolled back by an alarm", "Not stopped",
            "Seconds to alarm (median, range)", "Seconds from alarm to alias",
            "Replayed requests answered by the bad version"]
    footer = "Source `measured`. Requests are replayed, not real."
    if planted == 12:
        footer += (" Twelve drills are too few for a rate: 12 of 12 stopped still allows a miss in about"
                   " 1 release of 5.")
    canary = sum(r["stopped_at"] == "canary" for r in drill["runs"] if r["fault"] in FAULTS)
    if canary:
        footer += f" {canary} planted runs were stopped at the canary without an alarm and are in no column."
    job_only = sum(r["stopped_at"] == "alarm" and r.get("by_function") is False for r in drill["runs"])
    if job_only:
        footer += (f" In {job_only} of the runs counted under an alarm the release job rolled back and the"
                   " rollback function did not: these count as failed runs.")
    return _table(head, lines) + "\n\n" + footer + stopped_drills(results)


def measured_rows(results) -> str:
    detail = results / "detail"
    release, rebuild = _json(detail / "b17-release.json"), _json(detail / "b17-rebuild.json")
    drill, cost = _json(detail / "b17-drill.json"), _json(detail / "b17-cost.json")
    good = [r for r in drill["runs"] if r["fault"] == "good"] if drill else []
    return "\n".join([
        "- Time from approval to full weight: "
        + (f"{release['approval_to_full_weight_s']:g} s (measured)." if release else NOT_RUN),
        "- Rebuilds equal: " + (f"{rebuild['equal']} of {rebuild['builds']}. Measured,"
                                f" {_exact(rebuild['equal'], rebuild['builds'])}." if rebuild else NOT_RUN),
        "- Good releases wrongly stopped: "
        + (f"{sum(r['stopped_at'] != 'none' for r in good)} of {len(good)}. Measured,"
           f" {_exact(sum(r['stopped_at'] != 'none' for r in good), len(good))}." if good else NOT_RUN),
        "- Cost per release and per idle day: "
        + (f"{cost['usd_per_release']} USD and {cost['usd_per_idle_day']} USD (estimate from measured use)."
           if cost else NOT_RUN),
    ])


def sign_flip_p(differences) -> float:
    """Exact two-sided sign-flip test of integer paired differences, one per task."""
    chance = {0: 1.0}
    for step in (abs(d) for d in differences if d):
        following = {}
        for total, p in chance.items():
            for moved in (total + step, total - step):
                following[moved] = following.get(moved, 0.0) + p / 2
        chance = following
    observed = abs(sum(differences))
    return sum(p for total, p in chance.items() if abs(total) >= observed)


def sensitivity(rows, rules, task_ids, trials) -> str:
    """The llm arm as the mean of its trials per task against rules; a missing trial is not correct."""
    right = dict.fromkeys(task_ids, 0)
    for row in rows:
        right[row["task_id"]] += bool(row["is_correct"])
    differences = [right[t] - trials * rules[t] for t in task_ids]
    n = len(task_ids)
    line = ["llm", str(n), f"{sum(right.values()) / trials:.2f} of {n}",
            f"{sum(differences) / trials:+.2f} of {n}, " + paired_points([d / trials for d in differences]),
            f"{sign_flip_p(differences):.3g}"]
    head = ["Arm", "Tasks", "Correct, mean per task", "Paired difference to rules, mean per task",
            "Sign-flip p (exact, two-sided)"]
    return ("Sensitivity table (pre-specified): mean per task instead of the majority of the trials.\n\n"
            + _table(head, [line]))


def scoreboard(results, plan) -> str:
    rows = (_rows(results / "b17-scoreboard-offline.ndjson")
            + _rows(results / "detail" / "b17-scoreboard-offline-partial.ndjson")
            + _rows(results / "b17-scoreboard.ndjson"))
    if not rows:
        return "\n\n".join([NOT_RUN] + leakage(results, plan))
    if any(r["plan_sha256"] != planfile.plan_sha256(plan) for r in rows):
        raise ValueError("a result row carries another plan_sha256")
    sources = {r["source"] for r in rows}
    if len(sources) != 1:
        raise ValueError("sim, measured and real rows are never pooled")
    cascade = _json(results / "detail" / "b17-cascade.json") or {}
    escalated = cascade.get("escalated", {})
    names = {entry["taskset_sha256"]: name for name, entry in plan["tasksets"].items()}
    head = ["Arm", "Correct k of n", "Exact interval", "Paired difference to rules", "Escalated",
            "Wrong among non-escalated", "USD per 1,000", "p95 ms"]
    parts = []
    for taskset in sorted({r["taskset_sha256"] for r in rows}):
        here = [r for r in rows if r["taskset_sha256"] == taskset]
        task_ids = sorted({r["task_id"] for r in here if r["arm"] == "rules"})
        if not task_ids:
            raise ValueError("no rows of the arm rules to compare with")
        by_arm = {arm: [r for r in here if r["arm"] == arm] for arm in ARMS}
        rules = grading.task_outcomes(by_arm["rules"], task_ids, 1)
        lines, notes = [], []
        for arm in ARMS:
            found = by_arm[arm]
            if not found:
                continue
            trials = plan["scoreboard"]["trials"] if arm == "llm" else 1
            outcomes = grading.task_outcomes(found, task_ids, trials)
            sent = set(escalated.get(taskset, [])) if arm == "cascade" else set()
            if arm == "cascade" and taskset not in escalated:
                raise ValueError("cascade rows without the list of escalated tasks")
            ungraded = arm == "cascade" and any(r["outcome"] == "escalated" for r in found)
            correct = interval = paired = "no LLM answers"
            cost = sum(float(r["cost_usd"]) for r in found) / len(task_ids) * 1000
            if not ungraded:
                k, n, (low, high) = grading.correct_interval(outcomes)
                correct, interval = f"{k} of {n}", f"{low:.3f} to {high:.3f}"
                b = sum(outcomes[t] and not rules[t] for t in task_ids)
                c = sum(rules[t] and not outcomes[t] for t in task_ids)
                paired = "reference" if arm == "rules" else (
                    f"{b - c:+d} of {n} ({b} better, {c} worse), "
                    + paired_points([int(outcomes[t]) - int(rules[t]) for t in task_ids]))
                if arm == "model" and names.get(taskset) == plan["scoreboard"]["primary"]["taskset"]:
                    paired += f", exact McNemar p = {mcnemar_exact_p(b, c):.3g}"
                if arm == "llm":
                    notes.append(f"llm: USD per 1,000 tasks is for {trials} calls per task;"
                                 f" for one call it is {cost / trials:.4f}.")
                    notes.append(sensitivity(found, rules, task_ids, trials))
                if outcomes.missing_trials:
                    notes.append(f"{arm}: {outcomes.missing_trials} missing trials, counted as not correct.")
            kept = [t for t in task_ids if t not in sent]
            times = sorted(r["latency_ms"] for r in found if r["latency_ms"] is not None)
            lines.append([
                arm, correct, interval, paired,
                f"{len(sent)} of {len(task_ids)}" if arm == "cascade" else "none",
                f"{sum(not outcomes[t] for t in kept)} of {len(kept)}"
                + (f" ({_exact(sum(not outcomes[t] for t in kept), len(kept))})" if kept else ""),
                # Without the LLM calls of the escalated tasks both numbers would look too good.
                "no LLM answers" if ungraded else f"{cost:.4f}",
                "no LLM answers" if ungraded else
                f"{times[ceil(0.95 * len(times)) - 1]:g}" if times else "not measured",
            ])
        drawn = cascade.get("random_deferral", {}).get(taskset)
        if drawn:
            notes.append(f"Random deferral at the same escalation rate, mean of {drawn['draws']} draws:"
                         f" {drawn['mean_correct']:.1f} of {drawn['n']} correct.")
        title = f"Task set {names.get(taskset, taskset[:16])}, source `{next(iter(sources))}`, interval `cp_interval`."
        parts.append("\n\n".join([title, _table(head, lines)] + notes))
    footer = "Tasks are simulated; the order of the arms depends on the published noise settings. LLM rows rest on 200 tasks."
    return "\n\n".join(parts + [footer] + leakage(results, plan))


def baseline(results, plan) -> str:
    """On how many test tasks the rules fail (wrong or abstain), per task set."""
    rows = [r for r in _rows(results / "b17-scoreboard-offline.ndjson") if r["arm"] == "rules"]
    if not rows:
        return NOT_RUN
    if any(r["plan_sha256"] != planfile.plan_sha256(plan) for r in rows):
        raise ValueError("a result row carries another plan_sha256")
    sources = {r["source"] for r in rows}
    if len(sources) != 1:
        raise ValueError("sim, measured and real rows are never pooled")
    lines = []
    for taskset in sorted({r["taskset_sha256"] for r in rows}):
        here = [r for r in rows if r["taskset_sha256"] == taskset]
        outcomes = grading.task_outcomes(here, sorted({r["task_id"] for r in here}), 1)
        k, n = len(outcomes) - sum(outcomes.values()), len(outcomes)
        low, high = cp_interval(k, n, 0.95)
        lines.append(f"- Task set `{taskset[:16]}`: the rules fail on {k} of {n} test tasks"
                     f" (wrong or abstain; source `{next(iter(sources))}`, `cp_interval` {low:.3f} to {high:.3f}).")
    return "\n".join(lines)


def leakage(results, plan) -> list:
    found = _json(results / "detail" / "b17-leakage.json")
    if not found:
        return []
    if found["plan_sha256"] != planfile.plan_sha256(plan):
        raise ValueError("the leakage table carries another plan_sha256")
    lines = []
    for row in found["rows"]:
        low, high = cp_interval(row["correct"], row["n"], 0.95)
        lines.append([row["split"], f"{row['correct']} of {row['n']}", f"{low:.3f} to {high:.3f}"])
    return [f"Leakage drill, one model (`{found['model']}`), source `{found['source']}`, interval `cp_interval`.",
            _table(["Held out by", "Correct k of n", "Exact interval"], lines),
            "Tasks of one group are not independent, so these intervals are narrower than they should be."]


def replace_section(text, heading, body) -> str:
    """Replace what stands between the heading line and the next heading."""
    lines = text.split("\n")
    start = lines.index(heading)
    end = next((i for i in range(start + 1, len(lines)) if lines[i].startswith("#")), len(lines))
    return "\n".join(lines[: start + 1] + ["", body, ""] + lines[end:])


def check_drill_plan(results, plan) -> None:
    """The release table is made from the drill, so its rows must carry this plan."""
    rows = _rows(results / "b17-drill.ndjson")
    if not rows and not _json(results / "detail" / "b17-drill.json"):
        return
    if not rows or any(r["plan_sha256"] != planfile.plan_sha256(plan) for r in rows):
        raise ValueError("the drill has no result rows of this plan")


def build(text, results, plan) -> str:
    check_drill_plan(results, plan)
    text = replace_detectable(text, plan)
    text = replace_section(text, "### Measured baseline", baseline(results, plan))
    text = replace_section(text, "### Release path", release_table(results))
    text = replace_section(text, "### Measured rows", measured_rows(results))
    return replace_section(text, "### Scoreboard", scoreboard(results, plan))


def main() -> int:
    readme = ROOT / "README.md"
    text = build(readme.read_text(encoding="utf-8"), ROOT / "results", planfile.load_plan())
    readme.write_text(text, encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
