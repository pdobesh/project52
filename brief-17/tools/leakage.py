"""The leakage table (plan step 17): one model, three ways to hold tasks out. No AWS, no network.

    python tools/leakage.py

Random folds put variants of one group on both sides, group folds keep a group together, fresh groups
are the `test` split after a fit on all of `train`. The model is gradient boosting with fixed parameters,
which can use the group fingerprint f_01 to f_06. Fit and score use label_observed; the unit is the task.
Writes results/detail/b17-leakage.json.
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.extend([str(ROOT), str(ROOT / "plan")])

import planfile  # noqa: E402

from b17_release import gate, inputs  # noqa: E402
from b17_rules.classes import CLASSES  # noqa: E402
from b17_train import features, model  # noqa: E402
from b17_train.splits import group_folds  # noqa: E402

KIND, PARAMS = "hgb", {"learning_rate": 0.1, "max_leaf_nodes": 31}


def leakage(root, plan):
    import numpy

    files = inputs.TaskFiles(root, "triage-v1")
    if files.sha256 != plan["tasksets"]["triage-v1"]["taskset_sha256"]:
        raise ValueError("triage-v1 differs from the plan")
    train, test = files.split("train"), files.split("test")
    services = features.services_of(train)

    def arrays(tasks):
        labels = gate.read_golden_labels(files.labels_path, [t["task_id"] for t in tasks])
        x = numpy.asarray(features.matrix(tasks, services), dtype=numpy.float32)
        return x, numpy.asarray([CLASSES.index(labels[t["task_id"]]) for t in tasks])

    def correct(x_fit, y_fit, x, y):
        estimator = model._estimator(KIND, PARAMS).fit(x_fit, y_fit)
        return int((model._probabilities(estimator, x).argmax(axis=1) == y).sum())

    x, y = arrays(train)
    rows = []
    for name, keys in (("random folds", [t["task_id"] for t in train]),
                       ("group folds", [t["group_id"] for t in train])):
        folds = numpy.array(group_folds(keys, model.N_SPLITS, model.SEEDS["cv"]))
        hits = sum(correct(x[folds != f], y[folds != f], x[folds == f], y[folds == f])
                   for f in range(folds.max() + 1))
        rows.append({"split": name, "correct": hits, "n": len(train)})
    rows.append({"split": "fresh groups", "correct": correct(x, y, *arrays(test)), "n": len(test)})
    return {"model": f"{KIND} {json.dumps(PARAMS, sort_keys=True)}", "source": "measured",
            "plan_sha256": planfile.plan_sha256(plan), "taskset_sha256": files.sha256, "rows": rows}


def write(results, table):
    (results / "detail").mkdir(parents=True, exist_ok=True)
    (results / "detail" / "b17-leakage.json").write_bytes(
        (json.dumps(table, sort_keys=True, indent=2) + "\n").encode("utf-8"))


def main():
    plan = planfile.load_plan()
    found = planfile.problems(plan)
    if found:
        print("\n".join(found), file=sys.stderr)
        return 1
    inputs.plan_of_tag(ROOT.parent, plan, planfile.plan_sha256)
    write(ROOT / "results", leakage(ROOT, plan))
    return 0


if __name__ == "__main__":
    sys.exit(main())
