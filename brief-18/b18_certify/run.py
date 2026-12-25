"""Make the certificate of the model leg: one look at the calibration labels.

python -m b18_certify.run --taskset-dir DIR --predictions FILE --golden-ids FILE --plan FILE
    [--cutoffs policy/cutoffs-v1.json] [--policy policy/policy-v1.json] [--out-dir results]
    [--source measured] [--check]

Order of work: check the hashes, recompute the committed cut-offs from scores alone, and only then
open the labels. A second start refuses to overwrite a certificate; `--check` recomputes it and
compares everything except the run ID and the time. `b18_certify.llm` adds the LLM leg afterwards.

Outputs: the final policy, `certificate-v1.json` (counts and bounds, no task), `b18-certificate.ndjson`
(`eval-result-v1`, one line per task and arm) and `detail/calibration-report-v1.json`.
"""

import argparse
import hashlib
import json
import math
import secrets
import sys
from datetime import datetime, timezone
from pathlib import Path

from b18_certify.errors import task_errors
from b18_certify.procedure import certify, count_passes, naive_choice
from b18_certify.score import ABSTAIN, NO_SCORE, TARGETS, model_scores, pick_cutoffs
from b18_certify.stats import cp_interval
from b18_decide.canon import sha256_obj
from b18_decide.core import POLICY_SCHEMA, decide

SUITE = "b18-certificate"
CERTIFICATE_SCHEMA = "b18-certificate/v1"
CUTOFFS_SCHEMA = "b18-cutoffs/v1"
NOTHING = "nothing certified, escalate everything"
X, DELTA = 0.10, 0.05
SPLIT = "calibration"
ROOT_SEED = 20270101
VOLATILE = ("run_id", "created_at", "occurred_at")
STUB_MODEL_ID = "b18-stub-logistic"  # the only model that `--source sim` accepts
RESULTS_DIR = Path(__file__).resolve().parents[1] / "results"  # the one look of a measured run


# --- files -------------------------------------------------------------------------------------

def file_sha256(path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def read_ndjson(path) -> list[dict]:
    with open(path, encoding="utf-8") as lines:
        return [json.loads(line) for line in lines if line.strip()]


def write_text(path, text: str) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")


def dump_json(obj) -> str:
    return json.dumps(obj, indent=2, sort_keys=True, allow_nan=False) + "\n"


def dump_ndjson(rows) -> str:
    return "".join(
        json.dumps(row, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n" for row in rows
    )


def check_listed(taskset_dir, name: str) -> None:
    """One file of a frozen set against its line in SHA256SUMS."""
    listed = {}
    for line in (Path(taskset_dir) / "SHA256SUMS").read_text(encoding="utf-8").splitlines():
        digest, _, path = line.partition(" ")
        listed[path.strip().lstrip("*")] = digest
    if listed.get(name) != file_sha256(Path(taskset_dir) / name):
        raise ValueError(f"{name} does not match SHA256SUMS")


def read_golden(path, expected: int | None = 200) -> list[str]:
    ids = Path(path).read_text(encoding="utf-8").split()
    if len(set(ids)) != len(ids) or (expected is not None and len(ids) != expected):
        raise ValueError(f"the golden list needs {expected} different IDs, it has {len(set(ids))}")
    return ids


def read_plan(path, source="measured") -> str:
    """`plan_sha256`. The code may not differ from the numbers in the plan, and a real run needs a
    plan without unfilled fields. Whether the owner has tagged it is checked by hand."""
    from plan.planfile import load_plan, plan_sha256, unfilled

    plan = load_plan(path)
    section = plan["certificate"]
    planned = (section["x"], section["delta"], tuple(section["cutoffs"]["target_shares"]))
    if planned != (X, DELTA, TARGETS):
        raise ValueError(f"X, delta or the shares of the cut-offs differ from the plan: {planned}")
    if source == "measured" and unfilled(plan):
        raise ValueError("the plan has unfilled fields: it is not tagged yet")
    return plan_sha256(plan)


def check_planned_inputs(plan_path, taskset_sha256: str, golden_path, n_golden: int) -> None:
    """A measured run uses the task set and the golden list that the plan names, or none."""
    from plan.planfile import load_plan

    sets = load_plan(plan_path)["tasksets"]
    golden = sets["golden_ids"]
    if sets["main"]["taskset_sha256"] != taskset_sha256:
        raise ValueError("the task set differs from tasksets.main.taskset_sha256 of the plan")
    if golden["sha256"] != file_sha256(golden_path):
        raise ValueError("the golden list differs from tasksets.golden_ids.sha256 of the plan")
    if not golden["n"] == n_golden == len(read_golden(golden_path, None)):
        raise ValueError("the number of golden tasks differs from tasksets.golden_ids.n of the plan")


# --- before the labels -------------------------------------------------------------------------

def calibration_rows(predictions, taskset_sha256: str) -> dict[str, list[dict]]:
    """The calibration lines of the three arms without trials, one line per task."""
    arms = {arm: [r for r in predictions if r["arm"] == arm and r["split"] == SPLIT
                  and r["taskset_sha256"] == taskset_sha256]
            for arm in ("model", "rules", "majority")}
    ids = {arm: sorted(r["task_id"] for r in rows) for arm, rows in arms.items()}
    if not ids["model"] or len(set(ids["model"])) != len(ids["model"]):
        raise ValueError("the arm model has no calibration line, or two for one task")
    if ids["rules"] != ids["model"] or ids["majority"] != ids["model"]:
        raise ValueError("the arms do not cover the same calibration tasks")
    return arms


def cutoff_document(predictions, golden_ids, *, taskset_sha256, plan_hash, predictions_sha256,
                    golden_ids_sha256) -> dict:
    """The six cut-offs from the scores of the golden tasks. No label goes in."""
    arms = calibration_rows(predictions, taskset_sha256)
    scores = model_scores(arms["model"] + arms["rules"])
    if not set(golden_ids) <= scores.keys():
        raise ValueError("a golden ID is not a calibration task")
    golden = [scores[task] for task in golden_ids]
    cutoffs = pick_cutoffs(golden)
    return {
        "schema": CUTOFFS_SCHEMA,
        "targets": list(TARGETS),
        "cutoffs": cutoffs,
        "golden_passed": [sum(score >= cutoff for score in golden) for cutoff in cutoffs],
        "n_golden": len(golden),
        "artefact_sha256": arms["model"][0]["artefact_sha256"],
        "golden_ids_sha256": golden_ids_sha256,
        "plan_sha256": plan_hash,
        "predictions_sha256": predictions_sha256,
        "taskset_sha256": taskset_sha256,
        "synthetic": True,
    }


# --- after the labels --------------------------------------------------------------------------

def make_policy(result: dict, cutoffs_doc: dict, rules_id: str) -> dict:
    """The final policy. It never points to the certificate, or the hashes would form a circle.

    When nothing is certified it holds the strictest cut-off with `certified = false`: the function
    escalates everything, and only a drill may use that cut-off, marked as uncertified.
    """
    chosen = result["chosen"]
    return {
        "schema": POLICY_SCHEMA,
        "certified": chosen is not None,
        "cutoff": chosen["cutoff"] if chosen else cutoffs_doc["cutoffs"][0],
        "x": result["x"],
        "delta": result["delta"],
        "taskset_sha256": cutoffs_doc["taskset_sha256"],
        "artefact_sha256": cutoffs_doc["artefact_sha256"],
        "plan_sha256": cutoffs_doc["plan_sha256"],
        "rules_id": rules_id,
    }


def draw_tasks(ids, m: int) -> set[str]:
    """One random choice of m tasks, by the seed rule of ds-interfaces-v1.md, section 4."""
    import numpy as np

    key = f"{ROOT_SEED}/triage/triage-v1/b18-random-deferral/0".encode()
    rng = np.random.Generator(np.random.PCG64(int.from_bytes(hashlib.sha256(key).digest()[:8], "big")))
    ordered = sorted(ids)
    return {ordered[i] for i in rng.permutation(len(ordered))[:m]}


def deferral_range(n: int, errors: int, m: int, conf: float = 0.95) -> dict:
    """Errors among m of n tasks drawn at random when `errors` of the n are wrong: hypergeometric.

    The mean and the central range that holds at least `conf`; exact, no simulation.
    """
    total, cumulative, low, high = math.comb(n, m), 0, None, None
    tail = (1 - conf) / 2
    for k in range(max(0, m - (n - errors)), min(errors, m) + 1):
        cumulative += math.comb(errors, k) * math.comb(n - errors, m - k)
        if low is None and cumulative / total > tail:
            low = k
        if high is None and cumulative / total >= 1 - tail:
            high = k
    return {"mean_k": m * errors / n, "low_k": low, "high_k": high}


def _count(arm: str, m: int, k: int) -> dict:
    low, high = cp_interval(k, m) if m else (None, None)
    return {"arm": arm, "m": m, "k": k, "low": low, "high": high}


def build(predictions, labels, golden_ids, cutoffs_doc, *, source="measured", run_id, now) -> dict:
    """Everything the certificate run writes, as objects."""
    if source not in ("measured", "sim"):
        raise ValueError("source is measured, or sim for a stand-in model")
    golden = set(golden_ids)
    arms = {arm: [r for r in rows if r["task_id"] not in golden]
            for arm, rows in calibration_rows(predictions, cutoffs_doc["taskset_sha256"]).items()}
    labels_by_id = {row["task_id"]: row for row in labels}
    scores = model_scores(arms["model"] + arms["rules"])
    wrong = {arm: task_errors(rows, labels_by_id) for arm, rows in arms.items()}
    cutoffs = cutoffs_doc["cutoffs"]
    result = certify(scores, wrong["model"], cutoffs, X, DELTA)
    counts = count_passes(scores, wrong["model"], cutoffs)
    naive = naive_choice(counts, X)

    policy = make_policy(result, cutoffs_doc, arms["rules"][0]["model_id"])
    policy_hash = sha256_obj(policy)

    # The automated tasks come from the decision function itself, so both describe one rule.
    lines = {task: [] for task in scores}
    for row in arms["model"] + arms["rules"]:
        lines[row["task_id"]].append(row)
    automated = {task for task, rows in lines.items()
                 if decide({"task_id": task}, rows, policy, "certified",
                           allow_uncertified=False)["decision"] == "automate"}
    chosen = result["chosen"]
    if len(automated) != (chosen["m"] if chosen else 0):
        raise RuntimeError("the decision function and the certificate automate different tasks")

    n, m = len(scores), len(automated)
    drawn = draw_tasks(scores, m)
    random_deferral = None
    if m:
        random_deferral = _count("random_deferral", m, sum(wrong["model"][task] for task in drawn))
        random_deferral |= deferral_range(n, sum(wrong["model"].values()), m)
    # Rules that abstain hand the task to a person: nothing is automated there.
    answered = {arm: {r["task_id"] for r in arms[arm] if r["pred"] != ABSTAIN}
                for arm in ("rules", "majority")}

    chosen_tasks = {
        "policy": automated,
        "rules": answered["rules"],
        "majority": answered["majority"],
        "random_deferral": drawn,
        "naive": {t for t, s in scores.items() if naive and s >= naive["cutoff"]},
    }
    results = []
    for arm in sorted(chosen_tasks):
        used = arm if arm in answered else "model"
        for task in sorted(scores):
            outcome = "escalated"
            if task in chosen_tasks[arm]:
                outcome = "wrong" if wrong[used][task] else "correct"
            results.append({
                "run_id": run_id, "suite_id": SUITE, "task_id": task, "arm": arm, "source": source,
                "taskset_sha256": policy["taskset_sha256"], "plan_sha256": policy["plan_sha256"],
                "config_hash": policy_hash if arm == "policy" else None, "trial_no": 1,
                "outcome": outcome, "is_correct": outcome == "correct", "violation": False,
                "synthetic": True, "input_tokens": 0, "output_tokens": 0, "cost_usd": "0",
                "latency_ms": None, "occurred_at": now,
            })

    baselines = [_count(arm, len(tasks), sum(wrong[arm][task] for task in tasks))
                 | {"abstained": n - len(tasks)} for arm, tasks in answered.items()]
    leg = {
        "leg": "model",
        "status": "certificate",
        "split": SPLIT,
        "taskset_sha256": policy["taskset_sha256"],
        "artefact_sha256": policy["artefact_sha256"],
        "predictions_sha256": cutoffs_doc["predictions_sha256"],
        "golden_ids_sha256": cutoffs_doc["golden_ids_sha256"],
        "n_tasks": n,
        "n_golden_excluded": len(golden),
        "n_unscored": sum(score == NO_SCORE for score in scores.values()),
        "trials_per_task": 1,
        "steps": result["steps"],
        "result": "certified" if chosen else "nothing_certified",
        "chosen": chosen,
        "naive": naive,
        "automate_all": _count("model", n, sum(wrong["model"].values())),
        "baselines": baselines,
        "random_deferral": random_deferral,
    }
    certificate = {
        "schema": CERTIFICATE_SCHEMA, "run_id": run_id, "created_at": now, "source": source,
        "synthetic": True, "plan_sha256": policy["plan_sha256"], "policy_sha256": policy_hash,
        "x": X, "delta": DELTA, "test": "exact_binomial_one_sided", "bound_fn": "cp_bound",
        "legs": [leg],
    }
    from b18_certify.report import calibration_report

    report = calibration_report(arms["model"] + arms["rules"], labels_by_id, cutoffs)
    for point in report["risk_coverage"]:
        if point["cutoff"] == NO_SCORE:  # not a JSON number; the tasks without a score pass no cut-off
            point["cutoff"] = None
    report |= {"source": source, "run_id": run_id, "plan_sha256": policy["plan_sha256"],
               "artefact_sha256": policy["artefact_sha256"]}
    return {"policy": policy, "certificate": certificate, "results": results, "report": report}


def add_description_leg(certificate: dict, leg: dict) -> dict:
    """A copy of the certificate with the LLM leg. The model leg and the policy stay as they are."""
    if leg.get("leg") == "model" or leg.get("status") != "description":
        raise ValueError("only a leg marked `description` may be added")
    others = [old for old in certificate["legs"] if old["leg"] != leg["leg"]]
    return certificate | {"legs": [*others, leg]}


def headline(certificate: dict) -> str:
    leg = certificate["legs"][0]
    chosen = leg["chosen"]
    if chosen is None:
        return f"{NOTHING} ({leg['n_tasks']} tasks, source {certificate['source']})"
    return (f"certified at X = {certificate['x']}: automated {chosen['m']} of {leg['n_tasks']}, errors "
            f"{chosen['k']} of {chosen['m']}, upper bound {chosen['upper']:.4f}, "
            f"source {certificate['source']}")


# --- command line ------------------------------------------------------------------------------

def _stable(obj):
    if isinstance(obj, dict):
        return {key: _stable(value) for key, value in obj.items() if key not in VOLATILE}
    return [_stable(value) for value in obj] if isinstance(obj, list) else obj


def differences(built: dict, paths: dict) -> list[str]:
    """Names of the committed outputs that differ from a recomputation. Later legs do not count."""
    bad = []
    for name, path in paths.items():
        if not path.is_file():
            bad.append(name)
            continue
        old = read_ndjson(path) if name == "results" else json.loads(path.read_text(encoding="utf-8"))
        if name == "certificate":
            old = old | {"legs": [leg for leg in old["legs"] if leg["leg"] == "model"]}
        new = json.loads(json.dumps(built[name]))
        if _stable(old) != _stable(new):
            bad.append(name)
    return bad


def add_input_arguments(parser) -> None:
    parser.add_argument("--taskset-dir", type=Path, required=True)
    parser.add_argument("--predictions", type=Path, required=True)
    parser.add_argument("--golden-ids", type=Path, required=True)
    parser.add_argument("--n-golden", type=int, default=200)
    parser.add_argument("--plan", type=Path, default=Path("plan/analysis-plan-v1.yaml"))
    parser.add_argument("--source", choices=("measured", "sim"), default="measured",
                        help="sim: a stand-in model, for example the stub")


def cutoffs_from_files(args) -> dict:
    """The cut-off document from the files named on the command line. Opens no label file."""
    predictions = read_ndjson(args.predictions)
    taskset_sha256 = file_sha256(args.taskset_dir / "SHA256SUMS")
    check_listed(args.taskset_dir, "tasks.ndjson")
    tasks = {r["task_id"] for r in read_ndjson(args.taskset_dir / "tasks.ndjson") if r["split"] == SPLIT}
    if tasks != {r["task_id"] for r in calibration_rows(predictions, taskset_sha256)["model"]}:
        raise ValueError("the predictions do not cover the calibration tasks of the frozen set")
    plan_hash = read_plan(args.plan, args.source)
    if args.source == "measured":
        check_planned_inputs(args.plan, taskset_sha256, args.golden_ids, args.n_golden)
    elif {r["model_id"] for r in predictions if r["arm"] == "model"} != {STUB_MODEL_ID}:
        raise ValueError(f"--source sim is only for the stub, model_id {STUB_MODEL_ID}")
    return cutoff_document(
        predictions, read_golden(args.golden_ids, args.n_golden),
        taskset_sha256=taskset_sha256, plan_hash=plan_hash,
        predictions_sha256=file_sha256(args.predictions),
        golden_ids_sha256=file_sha256(args.golden_ids))


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    add_input_arguments(parser)
    parser.add_argument("--cutoffs", type=Path, default=Path("policy/cutoffs-v1.json"))
    parser.add_argument("--policy", type=Path, default=Path("policy/policy-v1.json"))
    parser.add_argument("--out-dir", type=Path, default=Path("results"))
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args(argv)
    paths = {
        "policy": args.policy,
        "certificate": args.out_dir / "certificate-v1.json",
        "results": args.out_dir / f"{SUITE}.ndjson",
        "report": args.out_dir / "detail" / "calibration-report-v1.json",
    }
    try:
        if args.source == "measured" and args.out_dir.resolve() != RESULTS_DIR:
            raise ValueError("a measured run writes only to brief-18/results: the labels are looked at once")
        if not args.check and paths["certificate"].exists():
            raise ValueError("a certificate exists: the labels are looked at once (use --check)")
        cutoffs_doc = json.loads(args.cutoffs.read_text(encoding="utf-8"))
        if cutoffs_doc != cutoffs_from_files(args):
            raise ValueError("the committed cut-offs do not follow from the plan and the scores")
        check_listed(args.taskset_dir, "labels.ndjson")
        now = datetime.now(timezone.utc)
        built = build(
            read_ndjson(args.predictions), read_ndjson(args.taskset_dir / "labels.ndjson"),
            read_golden(args.golden_ids, args.n_golden), cutoffs_doc, source=args.source,
            run_id=f"b18-{now:%Y%m%dT%H%M%SZ}-{secrets.token_hex(4)}", now=f"{now:%Y-%m-%dT%H:%M:%SZ}")
    except (OSError, ValueError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    if args.check:
        bad = differences(built, paths)
        print("unchanged" if not bad else "differs: " + ", ".join(bad))
        return 1 if bad else 0
    write_text(paths["policy"], dump_json(built["policy"]))
    write_text(paths["results"], dump_ndjson(built["results"]))
    write_text(paths["report"], dump_json(built["report"]))
    write_text(paths["certificate"], dump_json(built["certificate"]))
    print(headline(built["certificate"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
