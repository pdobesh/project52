"""Writes the day-one stub in fixtures/stub/: 60 triage tasks, 20 tasks for the LLM leg, a stand-in model.

    python tools/make_stub.py            writes the files
    python tools/make_stub.py --check    builds them again in memory; exit 1 when a file differs

Numbers from the stub are never a result. The stub has no holdout split, because labels of a holdout may not be in
Git, not even invented ones. The classes are dealt out in turn and the hard cases are planted, so shares and accuracy
mean nothing. With 36 calibration tasks outside the golden list the first cut-off passes far fewer than 29 tasks:
"nothing certified" is the right answer here.
"""

import argparse
import hashlib
import json
import math
import sys
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np

STUB = Path(__file__).resolve().parents[1] / "fixtures" / "stub"
ROOT_SEED = 18
RUN_ID = "b18-20270101T000000Z-00000018"
RULES_ID = "b18-stub-rules"
CLASSES = ("cpu_saturation", "memory_leak", "crash_loop", "error_burst", "latency_regression", "queue_lag")
SERVICES = ("api", "auth", "billing", "search")
SIGNAL_WORDS = ("CPU use", "memory use", "restarts", "error rate", "p95 response time", "backlog age")
# x_01 to x_06 are the main signals of the classes in this order; x_07 to x_10 support four of them.
SUPPORT = {0: 7, 1: 6, 3: 8, 5: 9}
MAIN, SECOND, SUPPORTING = 2.6, 1.3, 1.6

# taskset_id: (splits, tasks that are ambiguous, tasks whose observed label is not the true class)
SETS = {
    "triage-stub-v1": ((("calibration", 48), ("test", 12)), {5, 20, 50}, {9, 31, 54}),
    "triage-llm-stub-v1": ((("calibration", 10), ("test", 10)), {7}, {12}),
}
GOLDEN = 12


# Seed rule and lines, as in ds-interfaces-v1.md, section 4

def seed_for(root_seed: int, *path: str) -> int:
    key = "/".join([str(root_seed), *path]).encode()
    return int.from_bytes(hashlib.sha256(key).digest()[:8], "big")


def rng_for(taskset_id, purpose, index):
    seed = seed_for(ROOT_SEED, "triage", taskset_id, purpose, str(index))
    return np.random.Generator(np.random.PCG64(seed))


def hex_id(taskset_id, kind, index):
    return hashlib.sha256(f"{taskset_id}/{kind}/{index}".encode()).hexdigest()[:16]


def dumps(value):
    """Sorted keys, no spaces, every float with 6 decimals."""
    if isinstance(value, float):
        text = f"{value:.6f}"
        return "0.000000" if text == "-0.000000" else text
    if isinstance(value, dict):
        return "{" + ",".join(f"{json.dumps(k)}:{dumps(value[k])}" for k in sorted(value)) + "}"
    if isinstance(value, (list, tuple)):
        return "[" + ",".join(dumps(v) for v in value) + "]"
    return json.dumps(value, ensure_ascii=False)


def ndjson(rows):
    return "".join(dumps(row) + "\n" for row in rows).encode()


def digest(data):
    return hashlib.sha256(data).hexdigest()


# Tasks and labels

def task_and_label(taskset_id, index, split, ambiguous, noisy):
    rng = rng_for(taskset_id, "task", index)
    true = index % 6
    other = (true + 1 + int(rng.integers(5))) % 6
    x = rng.standard_normal(10)
    x[true] += (MAIN + SECOND) / 2 if ambiguous else MAIN
    x[other] += (MAIN + SECOND) / 2 if ambiguous else SECOND
    if true in SUPPORT:
        x[SUPPORT[true]] += SUPPORTING
    x = [round(float(v), 6) for v in x]
    service = SERVICES[int(rng.integers(len(SERVICES)))]
    when = datetime(2027, 1, 4) + timedelta(minutes=int(rng.integers(40320)))
    strongest = max(range(6), key=lambda i: x[i])
    task_id = hex_id(taskset_id, "task", index)
    task = {
        "task_id": task_id,
        "group_id": hex_id(taskset_id, "group", index),
        "variant_no": 1,
        "split": split,
        "service": service,
        "ts": when.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "summary": f"{service}: {SIGNAL_WORDS[strongest]} above baseline for {int(rng.integers(3, 61))} minutes",
        **{f"x_{i:02d}": v for i, v in enumerate(x, 1)},
        **{f"f_{i:02d}": round(float(v), 6) for i, v in enumerate(rng.standard_normal(6), 1)},
    }
    label = {
        "task_id": task_id,
        "fault_class": CLASSES[true],
        "confuser_class": CLASSES[other],
        "difficulty": round(float(rng.beta(2, 2)), 6),
        "ambiguous": ambiguous,
        "label_observed": CLASSES[other if noisy else true],
        "bayes_p": 0.5 if ambiguous else 0.8,  # a placeholder: nothing in Brief 18 reads it
    }
    return task, label


def build_set(taskset_id):
    splits, ambiguous, noisy = SETS[taskset_id]
    names = [name for name, count in splits for _ in range(count)]
    pairs = [task_and_label(taskset_id, i, name, i in ambiguous, i in noisy) for i, name in enumerate(names)]
    pairs.sort(key=lambda pair: pair[0]["task_id"])  # the order of the lines says nothing about the class
    return [task for task, _ in pairs], [label for _, label in pairs]


# Predictions

def model_weights():
    """A stand-in for the model of Brief 17: written by hand, never fitted, and it sees no label."""
    weights = [[0.0] * 10 for _ in CLASSES]
    for i in range(6):
        weights[i][i] = 1.0
        if i in SUPPORT:
            weights[i][SUPPORT[i]] = 0.6
    return {"model_id": "b18-stub-logistic", "classes": list(CLASSES), "intercept": [0.3, 0.2, 0.1, 0.0, -0.1, -0.2],
            "weights": weights, "synthetic": True}


def model_answer(model, task):
    x = [task[f"x_{i:02d}"] for i in range(1, 11)]
    scores = [b + math.fsum(w * v for w, v in zip(row, x)) for b, row in zip(model["intercept"], model["weights"])]
    top = max(scores)
    exponents = [math.exp(s - top) for s in scores]
    p = [round(e / math.fsum(exponents), 6) for e in exponents]
    best = p.index(max(p))
    return CLASSES[best], p, p[best]


def rules_answer(task):
    """Thresholds in a fixed order, so that the rules and the model disagree on some tasks."""
    for signal, name in (("x_03", "crash_loop"), ("x_02", "memory_leak"), ("x_01", "cpu_saturation"),
                         ("x_06", "queue_lag"), ("x_04", "error_burst"), ("x_05", "latency_regression")):
        if task[signal] >= 2.0:
            return name
    return "abstain"


def predictions(tasks, taskset_sha256, model, artefact_sha256):
    rows = []
    for task in tasks:
        pred, p, p_max = model_answer(model, task)
        for arm, model_id, artefact, answer, probabilities, largest in (
            ("majority", "b18-stub-majority", None, CLASSES[0], None, None),
            ("rules", RULES_ID, None, rules_answer(task), None, None),
            ("model", model["model_id"], artefact_sha256, pred, p, p_max),
        ):
            rows.append({
                "taskset_sha256": taskset_sha256, "task_id": task["task_id"], "split": task["split"], "arm": arm,
                "model_id": model_id, "artefact_sha256": artefact, "config_hash": None, "trial_no": 1,
                "pred": answer, "p": probabilities, "p_max": largest, "run_id": RUN_ID,
            })
    return rows


def build():
    """Every file of the stub as bytes, by name."""
    tasks, labels = build_set("triage-stub-v1")
    llm_tasks, llm_labels = build_set("triage-llm-stub-v1")
    calibration = [t["task_id"] for t in tasks if t["split"] == "calibration"]
    golden = sorted(calibration, key=lambda i: digest(f"golden/{i}".encode()))[:GOLDEN]
    files = {
        "tasks.ndjson": ndjson(tasks),
        "labels.ndjson": ndjson(labels),
        "llm_tasks.ndjson": ndjson(llm_tasks),
        "llm_labels.ndjson": ndjson(llm_labels),
        "golden-ids.txt": "".join(f"{i}\n" for i in sorted(golden)).encode(),
        "model-stub.json": (json.dumps(model_weights(), indent=1, sort_keys=True) + "\n").encode(),
    }
    # The predictions carry the hash of this list, so they cannot be on it.
    files["SHA256SUMS"] = "".join(f"{digest(files[name])}  {name}\n" for name in sorted(files)).encode()
    files["predictions.ndjson"] = ndjson(predictions(
        tasks, digest(files["SHA256SUMS"]), model_weights(), digest(files["model-stub.json"])))
    return files


def differences(folder=STUB):
    """Names of the files that are not what the generator writes, and of files it does not know."""
    files, folder = build(), Path(folder)
    known = set(files) | {"README.md"}
    wrong = [name for name, data in files.items()
             if not (folder / name).is_file() or (folder / name).read_bytes() != data]
    return sorted(wrong + [p.name for p in folder.iterdir() if p.name not in known])


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true")
    if parser.parse_args(argv).check:
        wrong = differences()
        print(f"differs: {', '.join(wrong)}" if wrong else "the stub is what the generator writes")
        return 1 if wrong else 0
    STUB.mkdir(parents=True, exist_ok=True)
    for name, data in build().items():
        (STUB / name).write_bytes(data)
    return 0


if __name__ == "__main__":
    sys.exit(main())
