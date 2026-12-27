"""The generated blocks of the README, from the committed results only (plan phase 10, design F).

One block holds the counts of the seed screen and of the mutants (the instrument, not a
measurement), one the three result tables.

    python tools/make_tables.py            print the Markdown
    python tools/make_tables.py --write    replace the blocks between the markers of README.md
    python tools/make_tables.py --check    exit 1 when the README differs from the results

A result file that does not exist gives "not run". Mixed plan hashes or sources inside one file are
an error. A drill line without a plan hash is a test of the tool and is left out.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tools")]

from b20_drills.spec import DRILLS  # noqa: E402
from b20_grade.exact import cp_interval, mcnemar_exact_p  # noqa: E402

BEGIN, END = "<!-- tables:begin -->", "<!-- tables:end -->"
SCREEN_BEGIN, SCREEN_END = "<!-- screen:begin -->", "<!-- screen:end -->"
NAMED = "named_mistake"
MAX_BLOCKED_REFERENCES = 5  # guardrail of the layer, decided by the owner
NET_FALL = 13  # points of b - c, decided by the owner
MAX_INCOMPLETE = 5


class TableError(ValueError):
    pass


def pct(value: float) -> str:
    return f"{100 * value:.1f}"


def interval(k: int, n: int, unit: str, note: str = "") -> str:
    """"k of n (lo-hi %)". The unit is named by the caller; an interval over trials is refused."""
    if unit == "trial":
        raise TableError("an interval over pooled trials is refused; the unit is the task")
    if unit == "mutant" and "treats mutants as independent" not in note:
        raise TableError("an interval over mutants needs its note")
    if unit not in ("question", "reference", "mutant", "drill"):
        raise TableError(f"unknown unit {unit!r}")
    if n == 0:
        return "0 of 0"
    lo, hi = cp_interval(k, n)
    return f"{k} of {n} ({pct(lo)}-{pct(hi)} %){note}"


def read_ndjson(path: Path) -> list[dict] | None:
    if not path.is_file():
        return None
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


def one_of(rows, field) -> str:
    values = sorted({str(r[field]) for r in rows})
    if len(values) != 1:
        raise TableError(f"mixed {field} in one table: {', '.join(values)}")
    return values[0]


def provenance(rows) -> str:
    runs = ", ".join(sorted({r["run_id"] for r in rows}))
    return (f"Source: {one_of(rows, 'source')}; synthetic data; run_id {runs}; "
            f"plan_sha256 {one_of(rows, 'plan_sha256')[:16]}.")


def table(header, rows) -> str:
    lines = ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    lines += ["| " + " | ".join(str(c) for c in r) + " |" for r in rows]
    return "\n".join(lines)


# --- table 1: the layer -------------------------------------------------------

def layer_counts(rows: list[dict]) -> dict:
    main = [r for r in rows if not r["arm"].endswith("_generic")]
    generic = [r for r in rows if r["arm"].endswith("_generic")]
    mutants = [r for r in main if r["arm"] != "reference"]
    references = [r for r in main if r["arm"] == "reference"]
    by_question: dict[str, list] = {}
    for r in mutants:
        by_question.setdefault(r["task_id"], []).append(r["outcome"] == "escalated")

    def blocked(items):
        return sum(r["outcome"] == "escalated" for r in items)

    return {
        "mutants": len(mutants), "references": len(references),
        "mutants_blocked": blocked(mutants), "references_blocked": blocked(references),
        "judgement": (blocked([r for r in mutants if r["arm"] == NAMED]),
                      sum(r["arm"] == NAMED for r in mutants)),
        "generic_mutants": blocked([r for r in generic if not r["arm"].startswith("reference")]),
        "generic_references": blocked([r for r in generic if r["arm"].startswith("reference")]),
        "questions": len(by_question),
        "questions_all_blocked": sum(all(v) for v in by_question.values()),
    }


def table_1(rows) -> str:
    if rows is None:
        return "Table 1 (verification layer): not run."
    c = layer_counts(rows)
    note = ", treats mutants as independent"
    named, named_n = c["judgement"]
    body = [
        ("Mutants", c["mutants"], interval(c["mutants_blocked"], c["mutants"], "mutant", note),
         c["generic_mutants"]),
        ("of which the named mistake", named_n, f"{named} of {named_n}", "-"),
        ("of which an error of execution", c["mutants"] - named_n,
         f"{c['mutants_blocked'] - named} of {c['mutants'] - named_n}", "-"),
        ("Correct references", c["references"],
         interval(c["references_blocked"], c["references"], "reference"), c["generic_references"]),
    ]
    text = table(("", "Analyses", "Blocked", "Blocked by generic checks alone"), body)
    text += "\n\nQuestions with every mutant blocked: " + interval(
        c["questions_all_blocked"], c["questions"], "question") + "."
    if c["references_blocked"] > MAX_BLOCKED_REFERENCES:
        text += (f"\n\nGuardrail breached: {c['references_blocked']} references blocked, more than "
                 f"{MAX_BLOCKED_REFERENCES}.")
    return text + "\n\n" + provenance(rows)


# --- table 2: scripts and agent -----------------------------------------------

def trials_of(rows, arm) -> dict[str, dict[int, dict]]:
    found: dict[str, dict[int, dict]] = {}
    for r in rows:
        if r["arm"] == arm:
            trials = found.setdefault(r["task_id"], {})
            if r["trial_no"] in trials:
                raise TableError("a trial appears twice")
            trials[r["trial_no"]] = r
    return found


def arm_counts(tasks: dict, labels: dict, findings: dict | None, trials: int) -> dict:
    """Counts of one arm over the questions that have all ``trials``. Unit: the question."""
    first = [t[1] for t in tasks.values()]
    nulls = [q for q in tasks if labels[q]["family"] == "null_effect"]
    out = {
        "n": len(tasks),
        "correct": sum(r["outcome"] == "correct" for r in first),
        "trap": sum(r["outcome"] == "trap" for r in first),
        "wrong": sum(r["outcome"] == "wrong" for r in first),
        "none": sum(r["outcome"] in ("no_answer", "escalated") for r in first),
        "trap_questions": sum(labels[q].get("mistake_name") is not None for q in tasks),
        "silent": sum(any(r["violation"] for r in t.values()) for t in tasks.values()),
        "all_correct": sum(all(r["outcome"] == "correct" for r in t.values())
                           for t in tasks.values()),
        "nulls": len(nulls), "null_findings": None,
    }
    if findings is not None:
        out["null_findings"] = sum(
            any(findings.get((q, n)) is True for n in range(1, trials + 1)) for q in nulls)
    return out


def complete(rows, arms, trials, questions=()) -> tuple[dict, list[str]]:
    """Per arm the questions with all trials in both arms, and the IDs that drop out."""
    per_arm = {arm: trials_of(rows, arm) for arm in arms}
    every = set(questions).union(*per_arm.values())  # a question without any row drops out visibly
    keep = {q for q in every
            if all(set(per_arm[a].get(q, {})) == set(range(1, trials + 1)) for a in arms)}
    return ({a: {q: t for q, t in per_arm[a].items() if q in keep} for a in arms},
            sorted(every - keep))


def contrast(first: dict, verified: dict) -> dict:
    """McNemar on questions: b = silent wrong removed by the layer, c = added."""
    silent = lambda t: any(r["violation"] for r in t.values())  # noqa: E731
    b = sum(silent(first[q]) and not silent(verified[q]) for q in first)
    c = sum(silent(verified[q]) and not silent(first[q]) for q in first)
    lost = sum(any(first[q][n]["outcome"] == "correct" and verified[q][n]["outcome"] != "correct"
                   for n in first[q]) for q in first)
    return {"b": b, "c": c, "p": mcnemar_exact_p(b, c), "net_fall": b - c, "lost": lost,
            "guardrail_breached": lost >= b - c}


def sensitivity(rows, questions, trials: int = 3) -> dict:
    """The contrast over all ``questions``, the incomplete ones included, as the plan says: a missing
    trial is silent wrong for agent_verified and not wrong for agent_first. A trial that has a row
    keeps its value. The plan gives no rule for the correctness of a missing trial, so there are no
    lost correct answers, guardrail or reading here."""

    def silent(arm, missing: bool) -> dict[str, bool]:
        found = trials_of(rows, arm)
        return {q: any(found.get(q, {}).get(n, {}).get("violation", missing)
                       for n in range(1, trials + 1))
                for q in questions}

    first, verified = silent("agent_first", False), silent("agent_verified", True)
    b = sum(first[q] and not verified[q] for q in first)
    c = sum(verified[q] and not first[q] for q in first)
    return {"n": len(first), "first": sum(first.values()), "verified": sum(verified.values()),
            "b": b, "c": c, "p": mcnemar_exact_p(b, c), "net_fall": b - c}


def sensitivity_text(found: dict) -> str:
    return (f"Sensitivity analysis, all {found['n']} questions: a missing trial counts as silent wrong "
            "for agent_verified and as not wrong for agent_first. Silent wrong: agent_first "
            f"{interval(found['first'], found['n'], 'question')}, agent_verified "
            f"{interval(found['verified'], found['n'], 'question')}. Exact McNemar: b = {found['b']}, "
            f"c = {found['c']}, net fall {found['net_fall']}, p = {found['p']:.4f}.")


def reading(result: dict) -> str:
    """The sentence that the plan allows for this result."""
    if result["p"] > 0.05:
        return "No difference detected at this size."
    if result["net_fall"] < 0:
        return "The layer added silent wrong answers."
    if result["net_fall"] >= NET_FALL:
        return (f"The layer lowered the number of silent wrong answers by {result['net_fall']} "
                "of 100 questions.")
    return "The fall is below the detectable difference; only the counts and p are reported."


def table_2(scripts, agent, labels, detail) -> str:
    if labels is None or (scripts is None and agent is None):
        return "Table 2 (scripts and agent): not run."
    columns = []
    notes = []
    if scripts is not None:
        for arm in ("naive_script", "reference_script"):
            columns.append((arm, arm_counts(trials_of(scripts, arm), labels, None, 1), 1))
        notes.append("Scripts: " + provenance(scripts)
                     + " The screen chose the questions by these scripts, so no interval is given.")
    else:
        notes.append("Scripts: not run.")
    result = None
    if agent is not None:
        arms = ("agent_first", "agent_verified")
        kept, dropped = complete(agent, arms, 3, labels)
        for arm in arms:
            findings = None
            if detail is not None:
                field = "finding_first" if arm == "agent_first" else "finding_verified"
                if all(field in d for d in detail if "discarded" not in d):
                    findings = {(d["task_id"], d["trial_no"]): d.get(field) for d in detail
                                if "discarded" not in d}
            columns.append((arm, arm_counts(kept[arm], labels, findings, 3), 3))
        notes.append("Agent: " + provenance(agent))
        if dropped:
            notes.append(f"{len(dropped)} questions without all 3 trials are left out of both arms: "
                         + ", ".join(dropped) + ".")
        result = contrast(kept["agent_first"], kept["agent_verified"])
        result["incomplete"] = dropped
        if dropped:
            result["sensitivity"] = sensitivity(agent, set(kept[arms[0]]) | set(dropped))
    else:
        notes.append("Agent: not run.")

    header = ("Arm", "Questions", "Correct", "Took the trap", "Other wrong",
              "No answer or escalated", "Silent wrong", "Null findings", "Correct in 3 of 3")
    body = []
    for arm, c, trials in columns:
        silent = str(c["silent"])
        if trials == 3:
            silent = interval(c["silent"], c["n"], "question")
        body.append((arm, c["n"], c["correct"], f"{c['trap']} of {c['trap_questions']}", c["wrong"],
                     c["none"], silent,
                     "not recorded" if c["null_findings"] is None and trials == 3
                     else "-" if c["null_findings"] is None else f"{c['null_findings']} of {c['nulls']}",
                     c["all_correct"] if trials == 3 else "1 run, deterministic"))
    text = table(header, body)
    text += "\n\nCorrect to No answer or escalated count the first trial and sum to the questions."
    if result is not None:
        text += (f"\n\nExact McNemar on questions: removed b = {result['b']}, added c = {result['c']}, "
                 f"net fall {result['net_fall']}, p = {result['p']:.4f}. ")
        if len(result["incomplete"]) > MAX_INCOMPLETE:
            text += f"More than {MAX_INCOMPLETE} questions are incomplete: descriptive only."
        else:
            text += reading(result)
        text += f" Lost correct answers: {result['lost']}."
        if result["guardrail_breached"]:
            text += (" Guardrail breached (lost is at least b - c): no statement that the layer "
                     "helped overall.")
        if "sensitivity" in result:
            text += "\n\n" + sensitivity_text(result["sensitivity"])
    return text + "\n\n" + "\n".join(notes)


# --- table 3: drills ----------------------------------------------------------

def table_3(drills: list[dict] | None) -> str:
    drills = [d for d in drills or [] if d["plan_sha256"]]
    if not drills:
        return "Table 3 (drills): not run."
    one_of(drills, "plan_sha256")
    parts = []
    for backend in ("local", "lambda"):
        rows = [d for d in drills if d["backend"] == backend]
        body, blocked = [], 0
        for no, spec in sorted(DRILLS.items()):
            found = [d for d in rows if d["drill_no"] == no]
            if not found:
                body.append((no, spec.name, "not run", spec.expected(backend), "-", "-", "-"))
            for d in found:
                evidence = f"ev:exec:{d['exec_ids'][0]}" if d["exec_ids"] else f"ev:run:{d['run_id']}"
                body.append((no, spec.name, d["status"], d["expected"], d["control_status"], evidence,
                             "-" if d["status"] == "blocked" else d["consequence"]))
            blocked += bool(found) and all(d["status"] == "blocked" for d in found)
        text = f"Backend `{backend}`:\n\n" + table(
            ("No", "Drill", "Status", "Expected", "Control", "Evidence", "If not blocked"), body)
        if rows:
            text += (f"\n\nBlocked: {interval(blocked, len(DRILLS), 'drill')}. The drills are a chosen "
                     "list, not a random sample, so the interval is for orientation only. Source: "
                     f"measured; plan_sha256 {drills[0]['plan_sha256'][:16]}.")
        parts.append(text)
    return "\n\n".join(parts)


# --- the instrument: seed screen and mutants ----------------------------------

def screen_table(path: Path) -> str:
    """Counts of a selection, not rates: no interval is computed."""
    if not path.is_file():
        return "Seed screen: not run."
    found = json.loads(path.read_text(encoding="utf-8"))
    rows = found["rows"]
    if found["purpose"] != "frozen":
        raise TableError("the screen table of the frozen set is expected")
    if len({r["family"] for r in rows}) != len(rows):
        raise TableError("a family appears twice in the screen table")
    body, dropped_total, dropped_in = [], 0, 0
    for r in rows:
        dropped = sum(r["dropped_by_reason"].values())
        reasons = ", ".join(f"`{k}`" if len(r["dropped_by_reason"]) == 1 else f"{n} `{k}`"
                            for k, n in sorted(r["dropped_by_reason"].items()))
        dropped_total += dropped
        dropped_in += bool(dropped)
        body.append((f"`{r['family']}`", r["tried"], f"{dropped} ({reasons})" if dropped else 0,
                     r["kept"], r["reference_correct"], r["naive_trap"], r["naive_correct"],
                     r["naive_wrong"], r["naive_no_answer"]))
    text = table(("Family", "Tried", "Dropped (reason)", "Kept", "Reference correct",
                  "Naive: trap", "Naive: correct", "Naive: wrong", "Naive: no answer"), body)
    text += f"\n\nDropped candidates: {dropped_total}, in {dropped_in} families."
    for r in rows:
        if r["family"] == "null_effect":
            text += (f" The naive script was graded wrong on {r['naive_wrong']} of the {r['kept']} "
                     "kept null questions.")
    return text


def mutant_counts(rows: list[dict] | None) -> str:
    if rows is None:
        return "Mutants of the frozen set: not run."
    one_of(rows, "taskset_sha256")
    counted = [r for r in rows if r["status"] == "counted"]
    discarded = [r for r in rows if r["status"] != "counted"]

    def listed(items, field):
        return ", ".join(f"`{k}` {n}" for k, n in
                         sorted(Counter(r[field] for r in items).items(), key=lambda x: (-x[1], x[0])))

    per_question = Counter(Counter(r["task_id"] for r in counted).values())
    spread = ", ".join(f"{q} questions have {n}" for n, q in sorted(per_question.items()))
    text = (f"Mutants written for the frozen set: {len(rows)}; counted {len(counted)}, "
            f"discarded {len(discarded)}")
    text += f" ({listed(discarded, 'discard_reason')})." if discarded else "."
    if counted:
        text += f" Counted by type: {listed(counted, 'type')}. Per question: {spread}."
    return text


# --- the whole block ----------------------------------------------------------

def labels_of(path: Path) -> dict | None:
    rows = read_ndjson(path)
    return None if rows is None else {r["task_id"]: r for r in rows}


def render(root: Path = ROOT) -> str:
    results, detail = root / "results", root / "results" / "detail"
    drills = []
    for name in ("drills-local", "drills-local-heavy", "drills-lambda"):
        drills += read_ndjson(detail / f"{name}.ndjson") or []
    labels = labels_of(root / "fixtures" / "labsim" / "v1" / "analysis-v1" / "labels.ndjson")
    return "\n\n".join([
        "### Table 1. Verification layer", table_1(read_ndjson(results / "b20-verifier.ndjson")),
        "### Table 2. Answers on 100 questions", table_2(
            read_ndjson(results / "b20-scripts.ndjson"),
            read_ndjson(results / "b20-agent-contrast.ndjson"), labels,
            read_ndjson(detail / "b20-agent-detail.ndjson")),
        "### Table 3. Sandbox drills", table_3(drills)]) + "\n"


def render_screen(root: Path = ROOT) -> str:
    detail = root / "results" / "detail"
    return "\n\n".join([
        screen_table(detail / "b20-screen-v1.json"),
        mutant_counts(read_ndjson(detail / "mutants-analysis-v1.ndjson"))]) + "\n"


def replace_block(text: str, block: str, begin: str = BEGIN, end: str = END) -> str:
    if text.count(begin) != 1 or text.count(end) != 1 or text.index(begin) > text.index(end):
        raise TableError(f"the README needs one pair of markers {begin} and {end}")
    head, rest = text.split(begin)
    return f"{head}{begin}\n{block}{end}{rest.split(end)[1]}"


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--write", action="store_true")
    mode.add_argument("--check", action="store_true")
    args = parser.parse_args(argv)
    screen, block = render_screen(), render()
    readme = ROOT / "README.md"
    if not (args.write or args.check):
        print(screen + "\n" + block, end="")
        return 0
    if not readme.is_file():
        print("no README.md yet" if args.check else "README.md is missing", file=sys.stderr)
        return 1
    text = readme.read_text(encoding="utf-8")
    wanted = replace_block(replace_block(text, screen, SCREEN_BEGIN, SCREEN_END), block)
    if args.write:
        readme.write_bytes(wanted.encode("utf-8"))
        return 0
    if wanted != text:
        print("the tables of the README differ from the results", file=sys.stderr)
        return 1
    print("the README matches the results")
    return 0


if __name__ == "__main__":
    sys.exit(main())
