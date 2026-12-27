"""predictions-v1 for Brief 18 (plan step 14a). Takes no labels."""
from b17_data.canonical import dumps
from b17_rules import predict as rules_predict
from b17_rules.classes import CLASSES

from .common import ALIAS_KEY, MODEL_ID, ReleaseError

SPLITS = {"triage-v1": ("calibration", "test", "holdout"),
          "triage-llm-v1": ("calibration", "test")}


def require_splits(taskset_id, split_tasks):
    """split_tasks(name) returns the task lines of a split; every split to predict has some."""
    empty = [split for split in SPLITS[taskset_id] if not split_tasks(split)]
    if empty:
        hint = (" (the owner generates tasks.holdout.ndjson and lists it in SHA256SUMS)"
                if "holdout" in empty else "")
        raise ReleaseError(f"{taskset_id} has no tasks in the split {', '.join(empty)}: "
                           f"predictions-v1 cannot be made{hint}")


def build(registry, run_id, tasksets, majority_class, predict_proba, llm_rows=()):
    """tasksets: {taskset_id: (taskset_sha256, {split: [task lines]})}.

    predict_proba(tasks) returns one list of six probabilities per task, in CLASSES order,
    from the released artefact named in alias#live.
    """
    item = registry.get(ALIAS_KEY)
    if item is None or item["state"] != "live":
        raise ReleaseError("predictions need alias#live in state live")
    lines, seen = [], set()
    for taskset_id, splits in SPLITS.items():
        taskset_sha256, by_split = tasksets[taskset_id]
        require_splits(taskset_id, by_split.get)
        for split in splits:
            tasks = by_split[split]
            probabilities = predict_proba(tasks)
            for task, p in zip(tasks, probabilities, strict=True):
                p = [float(value) for value in p]
                if len(p) != len(CLASSES):
                    raise ValueError("six probabilities expected")
                base = {"taskset_sha256": taskset_sha256, "task_id": task["task_id"],
                        "split": split, "config_hash": None, "trial_no": 1, "run_id": run_id}
                for arm, model_id, artefact, pred, probs in (
                        ("majority", "majority-class", None, majority_class, None),
                        ("rules", "triage-rules-v1", None, rules_predict(task), None),
                        ("model", MODEL_ID, item["artefact_sha256"],
                         CLASSES[p.index(max(p))], p)):
                    lines.append(dict(base, arm=arm, model_id=model_id,
                                      artefact_sha256=artefact, pred=pred, p=probs,
                                      p_max=max(probs) if probs else None))
    lines.extend(llm_rows)
    for line in lines:
        key = (line["taskset_sha256"], line["task_id"], line["arm"], line["trial_no"])
        if key in seen:
            raise ValueError("duplicate prediction key")
        seen.add(key)
    return lines


def to_ndjson(lines):
    return "".join(dumps(line) + "\n" for line in lines).encode()
