"""Scores the arms that need no live call, and the cascade (plan step 17). No AWS, no network.

    python tools/score_offline.py --model model.onnx --oof oof.jsonl [--llm results/b17-scoreboard.ndjson]

The model must be the released one of results/detail/b17-release.json. Each arm answers one task at a
time and is timed. Writes results/b17-scoreboard-offline.ndjson (eval-result-v1) and
results/detail/b17-cascade.json. Only labels of train (majority class) and of test are read. Each task set
has its own suite_id, b17-scoreboard-offline-<task set>, so that no table adds up two task sets. An arm
with escalated tasks that have no stored answer has no score on that set: its rows go to
results/detail/b17-scoreboard-offline-partial.ndjson, which the results page does not read.

Cascade: a task escalates when the model's p_max is below the value at position floor(quantile * n) of
the sorted out-of-fold p_max of train. An escalated task takes the stored answers of Nova Lite (correct
when most trials are correct), their cost, and their latency added to that of the model. Without them
it stays `escalated`. Random deferral sends the same number of tasks, drawn at random, to Nova Lite.
"""
import argparse
import json
import secrets
import sys
import time
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.extend([str(ROOT), str(ROOT / "plan"), str(ROOT / "tools")])

import planfile  # noqa: E402

from b17_data.canonical import dumps  # noqa: E402
from b17_release import gate, inputs  # noqa: E402
from b17_release.common import Clock, iso, sha256_hex  # noqa: E402
from b17_release.drill import seed_for  # noqa: E402
from b17_rules import predict as rules_predict  # noqa: E402
from b17_rules.classes import CLASSES  # noqa: E402

SUITE = "b17-scoreboard-offline"
SETS = ("triage-v1", "triage-llm-v1")


def cascade_threshold(oof_rows, train_ids, quantile):
    if sorted(row["task_id"] for row in oof_rows) != sorted(train_ids):
        raise ValueError("the out-of-fold file is not of this train split")
    values = sorted(row["p_max"] for row in oof_rows)
    return values[int(quantile * len(values))]


def timed(function, task):
    start = time.perf_counter()
    answer = function(task)
    return answer, round((time.perf_counter() - start) * 1000, 3)


def llm_by_task(rows, taskset_sha256, plan_hash, trials):
    """{task_id: the stored trial rows of arm llm}, only complete tasks of this set and plan."""
    found = {}
    for row in rows:
        if row["arm"] != "llm" or row["taskset_sha256"] != taskset_sha256:
            continue
        if row["plan_sha256"] != plan_hash:
            raise ValueError("a stored llm row carries another plan_sha256")
        found.setdefault(row["task_id"], {})[row["trial_no"]] = row
    return {task: list(by_trial.values()) for task, by_trial in found.items()
            if set(by_trial) <= set(range(1, trials + 1))}


def random_deferral(model_ok, llm_ok, sent, draws):
    """Mean number of correct tasks when `sent` random tasks go to Nova Lite instead."""
    import numpy

    generator = numpy.random.Generator(numpy.random.PCG64(
        seed_for(20270101, "release", "scoreboard", "random-deferral")))
    gain = numpy.array([int(b) - int(a) for a, b in zip(model_ok, llm_ok)])
    total = sum(int(numpy.sum(gain[generator.choice(len(gain), sent, replace=False)]))
                for _ in range(draws))
    return sum(model_ok) + total / draws


def score(root, plan, predict_proba, oof_rows, llm_rows, run_id, occurred_at):
    """Returns (eval-result-v1 rows, content of b17-cascade.json)."""
    plan_hash = planfile.plan_sha256(plan)
    sets = {name: inputs.TaskFiles(root, name) for name in SETS}
    for name, files in sets.items():
        if files.sha256 != plan["tasksets"][name]["taskset_sha256"]:
            raise ValueError(f"{name} differs from the plan")
    main = sets["triage-v1"]
    train_ids = [t["task_id"] for t in main.split("train")]
    majority = inputs.majority_class(train_ids, main.labels_path, CLASSES)
    threshold = cascade_threshold(oof_rows, train_ids, plan["cascade"]["quantile"])
    trials = plan["scoreboard"]["trials"]
    rows, cascade = [], {"threshold": threshold, "escalated": {}, "random_deferral": {}}

    suites = {files.sha256: f"{SUITE}-{name}" for name, files in sets.items()}

    def add(files, task_id, arm, outcome, latency, cost="0"):
        rows.append({"run_id": run_id, "suite_id": suites[files.sha256], "task_id": task_id, "arm": arm,
                     "source": "measured", "taskset_sha256": files.sha256, "plan_sha256": plan_hash,
                     "config_hash": None, "trial_no": 1, "outcome": outcome,
                     "is_correct": outcome == "correct", "violation": False, "synthetic": True,
                     "input_tokens": 0, "output_tokens": 0, "cost_usd": cost, "latency_ms": latency,
                     "occurred_at": occurred_at})

    for files in sets.values():
        tasks = files.split("test")
        labels = gate.read_golden_labels(files.labels_path, [t["task_id"] for t in tasks])
        stored = llm_by_task(llm_rows, files.sha256, plan_hash, trials)
        sent, model_ok, llm_ok = [], [], []
        for task in tasks:
            task_id, label = task["task_id"], labels[task["task_id"]]
            for arm, answer_of in (("majority", lambda _: majority), ("rules", rules_predict)):
                answer, latency = timed(answer_of, task)
                outcome = ("no_answer" if answer == "abstain"
                           else "correct" if answer == label else "wrong")
                add(files, task_id, arm, outcome, latency)
            p, latency = timed(predict_proba, task)
            best = max(range(len(CLASSES)), key=p.__getitem__)
            outcome = "correct" if CLASSES[best] == label else "wrong"
            add(files, task_id, "model", outcome, latency)
            model_ok.append(outcome == "correct")
            escalated = p[best] < threshold
            llm = stored.get(task_id)
            if llm:
                llm_ok.append(sum(r["is_correct"] for r in llm) > trials // 2)
            if not escalated:
                add(files, task_id, "cascade", outcome, latency)
                continue
            sent.append(task_id)
            if not llm:
                add(files, task_id, "cascade", "escalated", latency)
                continue
            times = [r["latency_ms"] for r in llm]
            add(files, task_id, "cascade", "correct" if llm_ok[-1] else "wrong",
                None if None in times else round(latency + sum(times), 3),
                format(sum(Decimal(r["cost_usd"]) for r in llm), "f"))
        if stored and len(llm_ok) != len(tasks):
            raise ValueError("stored llm answers cover only a part of the set")
        cascade["escalated"][files.sha256] = sent
        if llm_ok:
            draws = plan["cascade"]["random_deferral"]["draws"]
            cascade["random_deferral"][files.sha256] = {
                "draws": draws, "n": len(tasks),
                "mean_correct": random_deferral(model_ok, llm_ok, len(sent), draws)}
    return rows, cascade


def read_ndjson(path):
    return [json.loads(line) for line in Path(path).read_text(encoding="utf-8").splitlines()
            if line.strip()]


def write(results, rows, cascade):
    (results / "detail").mkdir(parents=True, exist_ok=True)
    unscored = {(row["suite_id"], row["arm"]) for row in rows if row["outcome"] == "escalated"}
    parts = {"b17-scoreboard-offline.ndjson": [], "detail/b17-scoreboard-offline-partial.ndjson": []}
    scored, partial = parts.values()
    for row in rows:
        (partial if (row["suite_id"], row["arm"]) in unscored else scored).append(row)
    for name, part in parts.items():
        (results / name).write_bytes("".join(dumps(row) + "\n" for row in part).encode("utf-8"))
    (results / "detail" / "b17-cascade.json").write_bytes((dumps(cascade) + "\n").encode("utf-8"))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--model", type=Path, required=True)
    parser.add_argument("--oof", type=Path, required=True)
    parser.add_argument("--llm", type=Path)
    args = parser.parse_args(argv)

    from b17_serve.model import load

    plan = planfile.load_plan()
    found = planfile.problems(plan)
    if found:
        print("\n".join(found), file=sys.stderr)
        return 1
    inputs.plan_of_tag(ROOT.parent, plan, planfile.plan_sha256)
    data = args.model.read_bytes()
    if sha256_hex(data) != inputs.released(ROOT)["artefact_sha256"]:
        print("score_offline: the model is not the released one", file=sys.stderr)
        return 1
    clock = Clock()
    run_id = f"b17-{clock.now().strftime('%Y%m%dT%H%M%SZ')}-{secrets.token_hex(4)}"
    rows, cascade = score(ROOT, plan, load(data), read_ndjson(args.oof),
                          read_ndjson(args.llm) if args.llm else [], run_id, iso(clock.now()))
    write(ROOT / "results", rows, cascade)
    return 0


if __name__ == "__main__":
    sys.exit(main())
