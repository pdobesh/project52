"""Step 13: the LLM leg, description only. The same procedure on the agreement score of four samples.

    python -m b18_certify.llm [--baselines FILE] [--out-dir results] [--allow-missing]

Reads the live run from <out-dir>, refuses an incomplete one, and adds the leg to certificate-v1.json, which
step 12 wrote. The model leg and the policy stay as they are. The procedure runs on `calibration`; `test`
shows the same cut-offs without a decision, and the two splits are never pooled.
"""

import argparse
import json
import sys
from collections import Counter
from collections.abc import Iterable, Mapping
from pathlib import Path

from b18_certify.errors import task_errors
from b18_certify.procedure import certify, count_passes
from b18_certify.score import ABSTAIN, LLM_CUTOFFS, LLM_TRIALS, llm_scores
from b18_certify.stats import cp_bound, cp_interval

SUITE = "llm-samples"
NOTHING = "nothing certified, escalate everything"


def fill_missing(rows: Iterable[Mapping], tasks: Mapping[str, str]) -> tuple[list[dict], int]:
    """Every task of `tasks` ({task_id: split}) with trials 1 to 4; a missing sample counts as `abstain`.

    Needed only when the call cap ended the run early. n stays; the number of filled samples is reported.
    """
    rows = [dict(row) for row in rows]
    if not rows:
        raise ValueError("no sample at all: there is nothing to describe")
    if {row["task_id"] for row in rows} - tasks.keys():
        raise ValueError("a prediction belongs to no planned task")
    have = {(row["task_id"], row["trial_no"]) for row in rows}
    missing = [(t, n) for t in tasks for n in range(1, LLM_TRIALS + 1) if (t, n) not in have]
    filled = [
        {**rows[0], "task_id": task, "split": tasks[task], "trial_no": number, "pred": ABSTAIN}
        for task, number in missing
    ]
    return rows + filled, len(missing)


def _count(k: int, m: int) -> dict:
    low, high = cp_interval(k, m)
    return {"m": m, "k": k, "low": low, "high": high}


def baselines(rows: Iterable[Mapping], labels: Mapping[str, Mapping], tasks: Iterable[str]) -> list[dict]:
    """`Automate everything` with an arm without a model, on the same tasks: errors k of m.

    An arm without any line on these tasks is left out; one with only some of them is an error.
    """
    tasks, found = set(tasks), []
    for arm in ("rules", "majority"):
        chosen = [row for row in rows if row["arm"] == arm and row["task_id"] in tasks]
        if not chosen:
            continue
        wrong = task_errors(chosen, labels, trials=1)
        if wrong.keys() != tasks:
            raise ValueError(f"arm {arm} does not answer every task")
        abstained = sum(row["pred"] == ABSTAIN for row in chosen)
        found.append({"arm": arm, **_count(sum(wrong.values()), len(wrong)), "abstained": abstained})
    return found


def describe(rows: list[dict], labels: Mapping[str, Mapping]) -> dict:
    """Distribution of the score: per score the tasks, how many are wrong, and the share of the score."""
    scores, wrong = llm_scores(rows), task_errors(rows, labels, trials=LLM_TRIALS)
    tally = Counter(scores.values())
    return {
        "n_tasks": len(scores),
        "scores": [
            {
                "score": value,
                "tasks": tally[value],
                "errors": sum(wrong[task] for task in scores if scores[task] == value),
                "share_interval": list(cp_interval(tally[value], len(scores))),
            }
            for value in LLM_CUTOFFS
        ],
        # Samples, not tasks: plain counts without an interval.
        "samples": len(rows),
        "unreadable_samples": sum(row["pred"] == ABSTAIN for row in rows),
    }


def llm_leg(
    predictions: Iterable[Mapping],
    labels: Mapping[str, Mapping],
    tasks: Mapping[str, str],
    baseline_rows: Iterable[Mapping] = (),
    x: float = 0.10,
    delta: float = 0.05,
) -> dict:
    """The entry `llm` in `legs` of certificate-v1.json.

    `tasks` is {task_id: split} of `calibration` and `test`. `baseline_rows` holds the arms `rules` and
    `majority`; lines of another task set are ignored.
    """
    if set(tasks.values()) != {"calibration", "test"}:
        raise ValueError("the LLM leg needs the splits calibration and test, and no other")
    rows, missing = fill_missing((row for row in predictions if row["arm"] == "llm"), tasks)
    if any(row["split"] != tasks[row["task_id"]] for row in rows):
        raise ValueError("a prediction names another split than its task")
    digest = rows[0]["taskset_sha256"]
    others = [row for row in baseline_rows if row["taskset_sha256"] == digest]
    by_split = {split: [row for row in rows if row["split"] == split] for split in ("calibration", "test")}
    parts = {}
    for split, chosen in by_split.items():
        ids = {row["task_id"] for row in chosen}
        parts[split] = {**describe(chosen, labels), "baselines": baselines(others, labels, ids)}

    def scored(split):
        return llm_scores(by_split[split]), task_errors(by_split[split], labels, trials=LLM_TRIALS)

    outcome = certify(*scored("calibration"), LLM_CUTOFFS, x, delta)
    parts["test"]["cutoffs"] = [
        {"cutoff": cutoff, "m": m, "k": k, "upper": cp_bound(k, m, 1 - delta, "upper")}
        for cutoff, m, k in count_passes(*scored("test"), LLM_CUTOFFS)
    ]
    return {
        "leg": "llm",
        "status": "description",
        "split": "calibration",
        "taskset_sha256": digest,
        "artefact_sha256": None,
        "model_id": rows[0]["model_id"],
        "config_hash": rows[0]["config_hash"],
        "live_run_id": rows[0]["run_id"],
        "trials_per_task": LLM_TRIALS,
        "missing_samples": missing,
        **parts["calibration"],
        "steps": outcome["steps"],
        "result": "nothing_certified" if outcome["chosen"] is None else "certified",
        "chosen": outcome["chosen"],
        "test": parts["test"],
        "statement": statement(outcome),
    }


def statement(outcome: Mapping) -> str:
    """One sentence for the README. It always says that the leg is a description."""
    chosen, first = outcome["chosen"], outcome["steps"][0]
    if chosen is None:
        result = NOTHING
        if (1 - outcome["x"]) ** first["m"] > outcome["delta"]:
            result += f" (only {first['m']} tasks with full agreement: too few even without an error)"
    else:
        result = (
            f"the procedure stops at agreement of at least {chosen['cutoff']}: "
            f"{chosen['k']} errors in {chosen['m']} automated tasks of {outcome['n']}"
        )
    return f"LLM leg, description only, not a certificate and not part of the policy: {result}."


def main(argv=None) -> int:
    from b18_certify.run import add_description_leg, dump_json, file_sha256, write_text
    from b18_live import complete, request
    from b18_live.grading import load_labels, load_tasks
    from b18_live.run import planned_tasks, taskset_sha256
    from plan.planfile import load_plan, plan_sha256

    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--baselines", type=Path, help="predictions-v1 lines of Brief 17")
    parser.add_argument("--out-dir", type=Path, default=request.ROOT / "results")
    parser.add_argument("--allow-missing", action="store_true", help="only when the call cap is used up")
    args = parser.parse_args(argv)
    config = request.load_config()
    folder = request.ROOT / config["taskset"]["path"]
    path = args.out_dir / "detail" / f"b18-{SUITE}.predictions.ndjson"
    certificate_path = args.out_dir / "certificate-v1.json"
    try:
        certificate = json.loads(certificate_path.read_text(encoding="utf-8"))
        predictions = complete.read_ndjson(path)
        tasks, plan_hash = load_tasks(folder), plan_sha256(load_plan())
        found = complete.findings(
            SUITE,
            complete.read_ndjson(args.out_dir / f"b18-{SUITE}.ndjson"),
            predictions,
            tasks,
            config,
            plan_hash,
            taskset_sha256(folder),
        )
        if args.allow_missing:
            found = [text for text in found if not text.endswith(" missing")]
        if certificate["plan_sha256"] != plan_hash:
            found.append("the certificate was made under another plan")
        if found:
            raise ValueError("; ".join(found))
        others = complete.read_ndjson(args.baselines) if args.baselines else []
        split_of = {task["task_id"]: task["split"] for task in planned_tasks(SUITE, config, tasks)}
        leg = llm_leg(predictions, load_labels(folder), split_of, others, certificate["x"], certificate["delta"])
    except (OSError, ValueError) as error:
        print(f"refused, nothing written: {error}", file=sys.stderr)
        return 2
    leg["predictions_sha256"] = file_sha256(path)
    write_text(certificate_path, dump_json(add_description_leg(certificate, leg)))
    print(leg["statement"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
