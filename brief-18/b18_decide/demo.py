"""Skeleton demo: the certificate on the stub and three decisions.

    python -m b18_decide.demo fixtures/stub/          (run from brief-18/)

Offline, no AWS. It reads the labels of the stub, so it is no part of the package of rl-ds-decide.
The figures describe a stand-in model on a few made-up tasks and nothing else.
"""
import argparse
import sys
from pathlib import Path

from b18_certify.errors import task_errors
from b18_certify.procedure import certify
from b18_certify.run import NOTHING, make_policy, read_golden, read_ndjson, read_plan
from b18_certify.score import model_scores, pick_cutoffs

from .canon import sha256_obj
from .core import decide

PLAN_PATH = Path(__file__).resolve().parents[1] / "plan" / "analysis-plan-v1.yaml"
MIN_AUTOMATED = 29  # 0.9 ** 29 <= 0.05 < 0.9 ** 28


def certificate(predictions, labels, golden_ids, plan_hash):
    """(result of the procedure, policy) on the calibration tasks that are not golden."""
    rows = [r for r in predictions if r["split"] == "calibration" and r["arm"] in ("model", "rules")]
    golden = set(golden_ids)
    scores = model_scores(rows)
    if not golden or not golden <= scores.keys():
        raise ValueError("the golden list does not fit the calibration tasks")
    cutoffs = pick_cutoffs([scores[task] for task in golden])
    model = [r for r in rows if r["arm"] == "model" and r["task_id"] not in golden]
    rules_id = next(r["model_id"] for r in rows if r["arm"] == "rules")
    wrong = task_errors(model, {row["task_id"]: row for row in labels})
    result = certify({task: scores[task] for task in wrong}, wrong, cutoffs)
    document = {
        "cutoffs": cutoffs,
        "taskset_sha256": model[0]["taskset_sha256"],
        "artefact_sha256": model[0]["artefact_sha256"],
        "plan_sha256": plan_hash,
    }
    return result, make_policy(result, document, rules_id)


def three_decisions(tasks, predictions, policy):
    """(what is shown, decision): the usual case, the other side of the cut-off, a changed model."""
    lines = {}
    for row in predictions:
        lines.setdefault(row["task_id"], []).append(row)
    tests = sorted((t for t in tasks if t["split"] == "test"), key=lambda t: t["task_id"])

    def first(reason, drill):
        for task in tests:
            made = decide(task, lines[task["task_id"]], policy, "certified", allow_uncertified=drill)
            if made["reason"] == reason:
                return task, made
        raise ValueError(f"no test task of the stub gives {reason}")

    if policy["certified"]:
        shown, passed = first("score_passed", False)
        shows = [("score at or above the cut-off", passed),
                 ("score below the cut-off", first("score_below_cutoff", False)[1])]
    else:
        shown, passed = first("score_passed_uncertified", True)
        normal = decide(shown, lines[shown["task_id"]], policy, "certified", allow_uncertified=False)
        shows = [("normal request, nothing is certified", normal),
                 ("the same task in a drill, uncertified policy", passed)]
    changed = [r | {"artefact_sha256": "0" * 64} if r["arm"] == "model" else r
               for r in lines[shown["task_id"]]]
    drill = not policy["certified"]
    shows.append(("the same task, another model digest",
                  decide(shown, changed, policy, "certified", allow_uncertified=drill)))
    return shows


def render(result, policy, shows) -> str:
    out = [
        "Brief 18 demo: synthetic stub, stand-in model, source sim. No statement about a released model.",
        f"Rule: X = {result['x']:.2f}, delta = {result['delta']:.2f}, {result['n']} calibration tasks, "
        "golden tasks left out",
        "",
    ]
    for number, step in enumerate(result["steps"], 1):
        head = f"cut-off {number}  {step['cutoff']:.6f}  automated {step['m']} of {result['n']}"
        if not step["tested"]:
            out.append(f"{head}  not tested")
            continue
        state = "accepted" if step["accepted"] else "failed, stop"
        bound = f"upper bound {step['upper']:.4f}" if step["m"] else "no bound"
        out.append(f"{head}  errors {step['k']} of {step['m']}  {bound}  p {step['p']:.4f}  {state}")
    chosen = result["chosen"]
    if chosen:
        verdict = (f"automated {chosen['m']} of {result['n']}, errors {chosen['k']} of {chosen['m']}, "
                   f"exact one-sided 95% upper bound {chosen['upper']:.4f}. The error rate is at most "
                   f"{result['x']:.2f}, certified under the stated assumptions on this data.")
    else:
        verdict = f"{NOTHING}."
        first = result["steps"][0]
        if first["m"] < MIN_AUTOMATED:
            verdict += (f" The first cut-off automates {first['m']} tasks; fewer than {MIN_AUTOMATED} "
                        "cannot certify, even without an error.")
    out += ["", f"Certificate: {verdict}",
            f"policy_sha256 {sha256_obj(policy)}", f"plan_sha256   {policy['plan_sha256']}", ""]
    for number, (title, made) in enumerate(shows, 1):
        score = "-" if made["score"] is None else f"{made['score']:.6f}"
        out.append(f"decision {number} ({title}): task {made['task_id']}  {made['decision']}  "
                   f"answer {made['answer'] or '-'}  score {score}  certified "
                   f"{'yes' if made['certified'] else 'no'}  reason {made['reason']}")
    out += ["", "Synthetic data, no regulated use."]
    return "\n".join(out) + "\n"


def run(folder, plan_path=PLAN_PATH) -> str:
    folder = Path(folder)
    predictions = read_ndjson(folder / "predictions.ndjson")
    result, policy = certificate(
        predictions, read_ndjson(folder / "labels.ndjson"),
        read_golden(folder / "golden-ids.txt", None), read_plan(plan_path, "sim"),
    )
    return render(result, policy, three_decisions(read_ndjson(folder / "tasks.ndjson"), predictions, policy))


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="python -m b18_decide.demo", description=__doc__.splitlines()[0])
    parser.add_argument("folder", type=Path, help="the folder of the stub")
    args = parser.parse_args(argv)
    try:
        text = run(args.folder)
    except (OSError, ValueError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    sys.stdout.write(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
