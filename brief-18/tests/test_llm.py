"""Step 13: agreement score, error per task, and the leg as a description."""

import hashlib
import json

import pytest

from b18_certify.llm import NOTHING, fill_missing, llm_leg, main
from b18_certify.score import llm_scores

A, B, X = "crash_loop", "queue_lag", "abstain"
GOOD, BAD, SPLIT = (A,) * 4, (B,) * 4, (A, B, B, B)


def lines(task, preds, split="calibration", arm="llm"):
    return [
        {
            "task_id": task,
            "split": split,
            "arm": arm,
            "trial_no": number,
            "pred": pred,
            "p": None,
            "p_max": None,
            "taskset_sha256": "a" * 64,
            "model_id": "amazon.nova-lite-v1:0" if arm == "llm" else arm,
            "artefact_sha256": None,
            "config_hash": None,
            "run_id": "r",
        }
        for number, pred in enumerate(preds, start=1)
    ]


def label(observed=A, ambiguous=False):
    return {"label_observed": observed, "ambiguous": ambiguous}


def make(calibration, test=(GOOD,)):
    """Tasks given by their four answers; the label is always A."""
    rows, tasks = [], {}
    for split, answers in (("calibration", calibration), ("test", test)):
        for number, preds in enumerate(answers):
            name = f"{split}-{number}"
            tasks[name] = split
            rows += lines(name, preds, split)
    return rows, {task: label() for task in tasks}, tasks


@pytest.mark.parametrize(
    "preds, score",
    [(GOOD, 3), ((A, A, B, A), 2), (SPLIT, 0), ((X, X, X, X), 0), ((X, A, A, A), 0), ((A, X, A, A), 2)],
)
def test_agreement_score(preds, score):
    assert llm_scores(lines("t", preds)) == {"t": score}


def test_nothing_certified_and_its_positive_twin():
    five = llm_leg(*make([GOOD] * 95 + [BAD] * 5 + [SPLIT] * 100))
    assert five["chosen"] is None and NOTHING in five["statement"]
    four = llm_leg(*make([GOOD] * 96 + [BAD] * 4 + [SPLIT] * 100))
    chosen = four["chosen"]
    # Cut-offs 2 and 1 add no task here, so they pass with the same counts; 0 adds 100 wrong tasks.
    assert (chosen["cutoff"], chosen["m"], chosen["k"]) == (1, 100, 4)
    for leg in (five, four):
        assert leg["status"] == "description" and "description only" in leg["statement"]


def test_too_few_tasks_with_full_agreement_is_said():
    other = [(A, B, A, A)] * 10
    assert "too few" in llm_leg(*make([GOOD] * 28 + other))["statement"]
    assert "too few" not in llm_leg(*make([GOOD] * 29 + other))["statement"]


def test_unit_is_the_task_and_splits_stay_apart():
    leg = llm_leg(*make([GOOD] * 200, [(A, A, B, A)] * 200))
    test = leg["test"]
    assert leg["n_tasks"] == test["n_tasks"] == 200 and leg["steps"][0]["m"] == 200
    # Less than full agreement is an error by definition.
    score_two = test["scores"][1]
    assert [score_two[name] for name in ("score", "tasks", "errors")] == [2, 200, 200]
    assert "accepted" not in str(test)


def test_ambiguous_task_is_wrong_with_full_agreement():
    rows, labels, tasks = make([GOOD] * 3)
    assert llm_leg(rows, labels, tasks)["steps"][0]["k"] == 0
    labels["calibration-0"] = label(ambiguous=True)
    assert llm_leg(rows, labels, tasks)["steps"][0]["k"] == 1


def test_missing_samples_count_as_unreadable_and_are_reported():
    rows, labels, tasks = make([GOOD] * 3)
    leg = llm_leg(rows[1:], labels, tasks)
    assert leg["missing_samples"] == 1
    assert (leg["n_tasks"], leg["samples"], leg["unreadable_samples"]) == (3, 12, 1)
    assert leg["steps"][0]["m"] == 2
    assert llm_leg(rows, labels, tasks)["missing_samples"] == 0
    with pytest.raises(ValueError):
        fill_missing([], tasks)


def test_baseline_on_the_same_tasks():
    rows, labels, tasks = make([GOOD] * 4)
    rules = [line for t, s in tasks.items() for line in lines(t, [B if t == "calibration-0" else A], s, "rules")]
    leg = llm_leg(rows, labels, tasks, rules)
    assert [(b["arm"], b["k"], b["m"]) for b in leg["baselines"]] == [("rules", 1, 4)]
    assert [(b["arm"], b["k"], b["m"]) for b in leg["test"]["baselines"]] == [("rules", 0, 1)]
    with pytest.raises(ValueError, match="does not answer every task"):
        llm_leg(rows, labels, tasks, rules[1:])


def test_other_splits_are_refused():
    rows, labels, tasks = make([GOOD])
    with pytest.raises(ValueError, match="splits"):
        llm_leg(rows, labels, {**tasks, "calibration-0": "development"})


@pytest.fixture
def live_run(tmp_path, monkeypatch):
    """A made-up complete run on a small task set: files as pull_results.py and step 12 leave them."""
    from b18_live import request
    from plan import planfile

    config = request.load_config()
    config["suites"]["llm-samples"]["splits"] = {"calibration": 3, "test": 2}
    config["taskset"]["path"] = str(tmp_path / "set")
    monkeypatch.setattr(request, "load_config", lambda: config)
    rows, labels, tasks = make([GOOD] * 3, [GOOD] * 2)
    folder, out = tmp_path / "set", tmp_path / "results"
    folder.mkdir()
    (out / "detail").mkdir(parents=True)

    def ndjson(items):
        return "".join(json.dumps(item) + "\n" for item in items).encode()

    sums = ""
    for name, items in (
        ("labels.ndjson", [{"task_id": task, **value} for task, value in labels.items()]),
        ("tasks.ndjson", [{"task_id": task, "split": split} for task, split in tasks.items()]),
    ):
        (folder / name).write_bytes(ndjson(items))
        sums += f"{hashlib.sha256(ndjson(items)).hexdigest()}  {name}\n"
    (folder / "SHA256SUMS").write_bytes(sums.encode())
    plan_hash = planfile.plan_sha256(planfile.load_plan())
    common = {"taskset_sha256": hashlib.sha256(sums.encode()).hexdigest(), "config_hash": request.config_hash(config)}
    rows = [{**row, **common} for row in rows]
    results = [
        {
            **common,
            **{name: row[name] for name in ("task_id", "arm", "trial_no", "run_id")},
            "suite_id": "b18-llm-samples",
            "plan_sha256": plan_hash,
            "source": "measured",
            "outcome": "correct",
        }
        for row in rows
    ]
    (out / "b18-llm-samples.ndjson").write_bytes(ndjson(results))
    (out / "detail" / "b18-llm-samples.predictions.ndjson").write_bytes(ndjson(rows))
    model = {"leg": "model", "status": "certificate"}
    certificate = {"plan_sha256": plan_hash, "x": 0.10, "delta": 0.05, "legs": [model]}
    (out / "certificate-v1.json").write_text(json.dumps(certificate), encoding="utf-8")
    return out


def test_command_adds_the_leg_and_keeps_the_model_leg(live_run, capsys):
    path = live_run / "certificate-v1.json"
    for _ in range(2):  # a second start replaces the leg, it does not add another
        assert main(["--out-dir", str(live_run)]) == 0
        legs = json.loads(path.read_text(encoding="utf-8"))["legs"]
        assert [(leg["leg"], leg["status"]) for leg in legs] == [("model", "certificate"), ("llm", "description")]
    assert NOTHING in capsys.readouterr().out


def test_command_refuses_an_incomplete_run(live_run, capsys):
    before = (live_run / "certificate-v1.json").read_bytes()
    path = live_run / "detail" / "b18-llm-samples.predictions.ndjson"
    path.write_bytes(b"".join(path.read_bytes().splitlines(keepends=True)[1:]))
    assert main(["--out-dir", str(live_run)]) == 2
    assert "1 of 20 missing" in capsys.readouterr().err
    assert (live_run / "certificate-v1.json").read_bytes() == before
    assert main(["--out-dir", str(live_run), "--allow-missing"]) == 0
    legs = json.loads((live_run / "certificate-v1.json").read_text(encoding="utf-8"))["legs"]
    assert legs[1]["missing_samples"] == 1
