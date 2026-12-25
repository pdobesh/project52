"""Definition of an error, merged to the unit of analysis: the task, never the trial.

This module reads labels. It never goes into the package of `rl-ds-decide`.
"""

from collections.abc import Iterable, Mapping


def task_errors(
    prediction_rows: Iterable[Mapping],
    labels_by_id: Mapping[str, Mapping],
    trials: int | None = None,
) -> dict[str, bool]:
    """True for a task when any trial differs from `label_observed` or the task is `ambiguous`.

    The lines belong to one arm of one task set. Every task needs the trials 1 to `trials`; without
    `trials`, the largest trial number in the lines. An incomplete task is an error, never skipped.
    """
    seen: dict[str, dict[int, str]] = {}
    sources = set()
    for row in prediction_rows:
        if not row.get("task_id"):
            raise ValueError("a prediction line has no task_id: trials are not the unit")
        answers = seen.setdefault(row["task_id"], {})
        if row["trial_no"] in answers:
            raise ValueError(f"repeated trial for task {row['task_id']}")
        answers[row["trial_no"]] = row["pred"]
        sources.add((row["arm"], row["taskset_sha256"], row["model_id"], row["artefact_sha256"]))
    if len(sources) > 1:
        raise ValueError("lines of more than one arm, task set or model")
    if trials is None:
        trials = max((number for answers in seen.values() for number in answers), default=0)
    expected = set(range(1, trials + 1))
    wrong = {}
    for task, answers in seen.items():
        if answers.keys() != expected:
            raise ValueError(f"task {task} does not have trials 1 to {trials}")
        if task not in labels_by_id:
            raise ValueError(f"task {task} has no label")
        label = labels_by_id[task]
        if not isinstance(label["ambiguous"], bool):
            raise ValueError(f"task {task}: ambiguous is not a boolean")
        wrong[task] = label["ambiguous"] or any(
            answer != label["label_observed"] for answer in answers.values()
        )
    return wrong
