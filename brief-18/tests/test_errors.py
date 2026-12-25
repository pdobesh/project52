"""Definition of an error and the unit of analysis."""

import pytest

from b18_certify.errors import task_errors


def row(task_id, pred, trial_no=1, arm="llm", **extra):
    return {
        "taskset_sha256": "0" * 64, "task_id": task_id, "arm": arm, "model_id": arm,
        "artefact_sha256": None, "trial_no": trial_no, "pred": pred, **extra,
    }


def label(observed="crash_loop", ambiguous=False, fault_class="crash_loop"):
    return {"label_observed": observed, "ambiguous": ambiguous, "fault_class": fault_class}


def test_one_trial():
    labels = {"ok": label(), "other": label("queue_lag"), "unclear": label(ambiguous=True)}
    rows = [row(task, "crash_loop") for task in labels]
    assert task_errors(rows, labels) == {"ok": False, "other": True, "unclear": True}


def test_the_observed_label_decides_and_abstain_is_wrong():
    labels = {"a": label("queue_lag", fault_class="crash_loop"), "b": label()}
    assert task_errors([row("a", "queue_lag"), row("b", "abstain")], labels) == {
        "a": False, "b": True,
    }


def test_one_wrong_trial_makes_the_task_wrong_and_the_unit_is_the_task():
    labels = {f"t{i}": label() for i in range(10)}
    rows = [row(task, "crash_loop", trial) for task in labels for trial in (1, 2, 3, 4)]
    assert task_errors(rows, labels, trials=4) == dict.fromkeys(labels, False)
    rows[2]["pred"] = "queue_lag"
    wrong = task_errors(rows, labels, trials=4)
    assert len(wrong) == 10 and [task for task in wrong if wrong[task]] == ["t0"]


def test_bad_input_is_refused():
    labels = {"a": label(), "b": label()}
    full = [row("a", "crash_loop", trial) for trial in (1, 2)]
    assert task_errors(full, labels) == {"a": False}
    bad = [
        full + [row("a", "crash_loop", 2)],
        full + [row("b", "crash_loop", 1)],
        [row("a", "crash_loop", 2)],
        [row("unknown", "crash_loop")],
        [row(None, "crash_loop")],
        [row("a", "crash_loop"), row("b", "crash_loop", arm="rules")],
        [row("a", "crash_loop"), row("b", "crash_loop", taskset_sha256="1" * 64)],
    ]
    for rows in bad:
        with pytest.raises(ValueError):
            task_errors(rows, labels)
    with pytest.raises(ValueError):
        task_errors(full, labels, trials=4)
    with pytest.raises(ValueError):
        task_errors([row("a", "crash_loop")], {"a": label(ambiguous="false")})
