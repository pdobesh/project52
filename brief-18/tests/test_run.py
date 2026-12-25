"""The certificate run on made-up predictions: one look, one rule, no task in the summary file."""

import hashlib
import json
import math
import re
from pathlib import Path

import pytest

from b18_certify import run
from b18_decide.canon import sha256_obj
from plan import planfile
from tools import pick_cutoffs

BRIEF = Path(__file__).resolve().parents[1]
PLAN = BRIEF / "plan" / "analysis-plan-v1.yaml"
SCHEMA = BRIEF.parent / "brief-16" / "contracts" / "eval-result-v1.schema.json"
N, GOLDEN = 1000, 200


def task(i):
    return hashlib.sha256(f"made-up/{i}".encode()).hexdigest()[:16]


def write(path, rows):
    path.write_bytes("".join(json.dumps(r, sort_keys=True) + "\n" for r in rows).encode())


def make(folder, wrong_from=0.8):
    """1,000 calibration tasks with falling p_max; the share `1 - wrong_from` at the bottom is wrong."""
    folder.mkdir(parents=True, exist_ok=True)
    ids = [task(i) for i in range(N)]
    write(folder / "tasks.ndjson", [{"task_id": t, "split": "calibration"} for t in ids])
    write(folder / "labels.ndjson",
          [{"task_id": t, "label_observed": "memory_leak" if i < wrong_from * N else "queue_lag",
            "ambiguous": False} for i, t in enumerate(ids)])
    sums = "".join(f"{run.file_sha256(folder / n)}  {n}\n" for n in ("labels.ndjson", "tasks.ndjson"))
    (folder / "SHA256SUMS").write_bytes(sums.encode())
    sha = run.file_sha256(folder / "SHA256SUMS")
    rows = []
    for i, t in enumerate(ids):
        base = {"taskset_sha256": sha, "task_id": t, "split": "calibration", "config_hash": None,
                "trial_no": 1, "run_id": "b17-made-up", "p": None, "p_max": None, "artefact_sha256": None}
        rows += [
            base | {"arm": "model", "model_id": run.STUB_MODEL_ID, "artefact_sha256": "a" * 64, "pred": "memory_leak",
                    "p_max": round(0.99 - 0.0005 * i, 6)},
            base | {"arm": "rules", "model_id": "rules-v1", "pred": "abstain" if i % 4 == 0 else "queue_lag"},
            base | {"arm": "majority", "model_id": "majority", "pred": "cpu_saturation"},
        ]
    write(folder / "predictions.ndjson", rows)
    (folder / "golden.txt").write_bytes("".join(f"{t}\n" for t in ids[::5]).encode())
    return folder


def arguments(folder, *more):
    return ["--taskset-dir", str(folder), "--predictions", str(folder / "predictions.ndjson"),
            "--golden-ids", str(folder / "golden.txt"), "--plan", str(PLAN), "--source", "sim", *more]


def pick(folder, *more):
    return pick_cutoffs.main(arguments(folder, "--out", str(folder / "cutoffs.json"), *more))


def certify(folder, *more):
    return run.main(arguments(folder, "--cutoffs", str(folder / "cutoffs.json"), "--policy",
                              str(folder / "policy.json"), "--out-dir", str(folder / "out"), *more))


@pytest.fixture(scope="module")
def done(tmp_path_factory):
    folder = make(tmp_path_factory.mktemp("run") / "set")
    assert pick(folder) == 0
    assert certify(folder) == 0
    return folder


def outputs(folder):
    certificate = json.loads((folder / "out" / "certificate-v1.json").read_text(encoding="utf-8"))
    policy = json.loads((folder / "policy.json").read_text(encoding="utf-8"))
    return certificate, policy, run.read_ndjson(folder / "out" / "b18-certificate.ndjson")


def by_arm(rows, arm):
    return [row["outcome"] for row in rows if row["arm"] == arm]


def test_cutoffs_need_no_labels(tmp_path):
    folder = make(tmp_path / "set")
    (folder / "labels.ndjson").unlink()
    assert pick(folder) == 0
    document = json.loads((folder / "cutoffs.json").read_text(encoding="utf-8"))
    assert document["golden_passed"] == [40, 70, 100, 130, 160, 190]
    assert document["cutoffs"] == sorted(document["cutoffs"], reverse=True)
    assert pick(folder) == 2  # set once
    assert pick(folder, "--check") == 0
    document["cutoffs"][0] += 0.01
    (folder / "cutoffs.json").write_text(json.dumps(document), encoding="utf-8")
    assert pick(folder, "--check") == 1


def test_certificate(done):
    certificate, policy, rows = outputs(done)
    leg = certificate["legs"][0]
    # Every fifth task is golden, from the best score on: 4 * (rank - 1) others lie above a cut-off.
    assert [step["m"] for step in leg["steps"]] == [156, 276, 396, 516, 636, 756]
    assert leg["steps"][-1]["accepted"] is False and leg["steps"][-1]["k"] == 116
    assert (leg["n_tasks"], leg["chosen"]["m"], leg["chosen"]["k"]) == (800, 636, 0)
    assert policy["certified"] is True and policy["cutoff"] == leg["chosen"]["cutoff"]
    assert certificate["policy_sha256"] == sha256_obj(policy)
    assert by_arm(rows, "policy").count("correct") == 636
    assert by_arm(rows, "policy").count("escalated") == 164


def test_result_lines(done):
    certificate, _, rows = outputs(done)
    golden = set((done / "golden.txt").read_text().split())
    assert len(rows) == 5 * 800 == len({(r["arm"], r["task_id"]) for r in rows})
    assert not golden & {r["task_id"] for r in rows}
    assert {r["plan_sha256"] for r in rows} == {certificate["plan_sha256"]} != {None}
    assert {r["config_hash"] for r in rows if r["arm"] == "policy"} == {certificate["policy_sha256"]}
    assert by_arm(rows, "rules").count("escalated") == certificate["legs"][0]["baselines"][0]["abstained"] > 0
    assert set(by_arm(rows, "majority")) == {"wrong"}
    if SCHEMA.is_file():
        from jsonschema import Draft202012Validator

        validator = Draft202012Validator(json.loads(SCHEMA.read_text(encoding="utf-8")))
        assert not [e.message for row in rows for e in validator.iter_errors(row)]
        assert list(validator.iter_errors(rows[0] | {"plan_sha256": "short"}))


def test_summary_names_no_task(done):
    text = (done / "out" / "certificate-v1.json").read_text(encoding="utf-8")
    assert not [i for i in range(N) if task(i) in text]


def test_one_look_and_check(done, capsys):
    assert certify(done) == 2
    assert "once" in capsys.readouterr().err
    assert certify(done, "--check") == 0
    policy = done / "policy.json"
    old = policy.read_text(encoding="utf-8")
    policy.write_text(old.replace('"certified": true', '"certified": false'), encoding="utf-8")
    try:
        assert certify(done, "--check") == 1
    finally:
        policy.write_text(old, encoding="utf-8")


def test_nothing_certified(tmp_path):
    folder = make(tmp_path / "set", wrong_from=0.0)
    assert pick(folder) == certify(folder) == 0
    certificate, policy, rows = outputs(folder)
    leg = certificate["legs"][0]
    assert run.headline(certificate).startswith("nothing certified, escalate everything")
    assert leg["chosen"] is None and leg["naive"] is None and leg["random_deferral"] is None
    # The strictest cut-off is kept for the drill only, marked as uncertified.
    assert policy["certified"] is False and policy["cutoff"] == leg["steps"][0]["cutoff"]
    assert set(by_arm(rows, "policy")) == {"escalated"}


def test_task_without_a_score(tmp_path):
    folder = make(tmp_path / "set")
    rows = run.read_ndjson(folder / "predictions.ndjson")
    assert rows[3]["arm"] == "model"
    rows[3]["pred"] = "abstain"
    write(folder / "predictions.ndjson", rows)
    assert pick(folder) == certify(folder) == 0
    certificate, _, lines = outputs(folder)
    leg = certificate["legs"][0]
    assert (leg["n_tasks"], leg["n_unscored"], leg["chosen"]["m"]) == (800, 1, 635)
    assert by_arm(lines, "policy").count("escalated") == 165
    report = json.loads((folder / "out" / "detail" / "calibration-report-v1.json").read_text(encoding="utf-8"))
    assert report["risk_coverage"][-1]["cutoff"] is None


def test_wrong_cutoffs_stop_before_the_labels(tmp_path, capsys):
    folder = make(tmp_path / "set")
    assert pick(folder) == 0
    document = json.loads((folder / "cutoffs.json").read_text(encoding="utf-8"))
    document["cutoffs"][5] = 0.1
    (folder / "cutoffs.json").write_text(json.dumps(document), encoding="utf-8")
    (folder / "labels.ndjson").unlink()  # opening it would give another error
    assert certify(folder) == 2
    assert "do not follow" in capsys.readouterr().err
    assert not (folder / "out").exists()


def test_changed_labels_are_refused(tmp_path, capsys):
    folder = make(tmp_path / "set")
    assert pick(folder) == 0
    with open(folder / "labels.ndjson", "ab") as file:
        file.write(b"\n")
    assert certify(folder) == 2
    assert "SHA256SUMS" in capsys.readouterr().err


def test_missing_prediction_is_refused(tmp_path):
    folder = make(tmp_path / "set")
    rows = run.read_ndjson(folder / "predictions.ndjson")
    write(folder / "predictions.ndjson", rows[3:])
    assert pick(folder) == 2


def test_real_run_needs_a_complete_plan(tmp_path):
    draft = tmp_path / "plan.yaml"
    text = PLAN.read_text(encoding="utf-8")
    draft.write_text(text + "\nextra: TO_FILL later\n", encoding="utf-8")
    assert len(run.read_plan(draft, "sim")) == 64
    with pytest.raises(ValueError, match="unfilled"):
        run.read_plan(draft, "measured")
    draft.write_text(text.replace("  delta: 0.05\n", "  delta: 0.06\n"), encoding="utf-8")
    with pytest.raises(ValueError, match="differ from the plan"):
        run.read_plan(draft, "sim")


def test_deferral_range():
    # 2 of 4 drawn, 2 of 4 wrong: 0, 1, 2 errors with probability 1/6, 4/6, 1/6.
    assert run.deferral_range(4, 2, 2) == {"mean_k": 1.0, "low_k": 0, "high_k": 2}
    assert run.deferral_range(4, 2, 2, conf=0.6) == {"mean_k": 1.0, "low_k": 1, "high_k": 1}
    assert run.deferral_range(10, 0, 5) == {"mean_k": 0.0, "low_k": 0, "high_k": 0}
    wide = run.deferral_range(800, 120, 600)
    assert math.isclose(wide["mean_k"], 90) and wide["low_k"] < 90 < wide["high_k"]


def test_llm_leg_changes_nothing_else(done):
    certificate, *_ = outputs(done)
    leg = {"leg": "llm", "status": "description"}
    twice = run.add_description_leg(run.add_description_leg(certificate, leg), leg)
    assert [entry["leg"] for entry in twice["legs"]] == ["model", "llm"]
    assert twice["legs"][0] == certificate["legs"][0]
    assert twice["policy_sha256"] == certificate["policy_sha256"]
    for bad in ({"leg": "llm", "status": "certificate"}, {"leg": "model", "status": "description"}):
        with pytest.raises(ValueError, match="description"):
            run.add_description_leg(certificate, bad)


def planned(folder, tmp_path, **changes):
    """Arguments of a measured run under a filled copy of the plan that names the files of `folder`."""
    text = PLAN.read_text(encoding="utf-8")
    plan = planfile.parse(text)
    plan = json.loads(re.sub(r'"TO_FILL[^"]*"', f'"{"0" * 64}"', json.dumps(plan)))
    plan["tasksets"]["main"]["taskset_sha256"] = run.file_sha256(folder / "SHA256SUMS")
    plan["tasksets"]["golden_ids"]["sha256"] = run.file_sha256(folder / "golden.txt")
    for name, value in changes.items():
        section, key = name.split("__")
        plan["tasksets"][section][key] = value
    (tmp_path / "plan.yaml").write_text(json.dumps(plan), encoding="utf-8")  # JSON is YAML
    return ["--plan", str(tmp_path / "plan.yaml"), "--source", "measured"]


def test_measured_run_follows_the_plan(tmp_path, monkeypatch, capsys):
    folder = make(tmp_path / "set")
    more = planned(folder, tmp_path)
    monkeypatch.setattr(run, "RESULTS_DIR", (folder / "out").resolve())
    assert pick(folder, *more) == certify(folder, *more) == 0
    capsys.readouterr()
    (folder / "labels.ndjson").unlink()  # a refusal comes before the labels
    assert certify(folder, *more, "--out-dir", str(folder / "again")) == 2
    assert "only to brief-18/results" in capsys.readouterr().err
    assert not (folder / "again").exists()


@pytest.mark.parametrize("changes, message", [
    ({"main__taskset_sha256": "1" * 64}, "taskset_sha256"),
    ({"golden_ids__sha256": "1" * 64}, "golden_ids.sha256"),
    ({"golden_ids__n": 199}, "golden_ids.n"),
])
def test_measured_run_refuses_other_files(tmp_path, capsys, changes, message):
    folder = make(tmp_path / "set")
    assert pick(folder, *planned(folder, tmp_path, **changes)) == 2
    assert message in capsys.readouterr().err
    assert not (folder / "cutoffs.json").exists()


def test_sim_is_only_for_the_stub(tmp_path, capsys):
    folder = make(tmp_path / "set")
    rows = run.read_ndjson(folder / "predictions.ndjson")
    for row in rows:
        if row["arm"] == "model":
            row["model_id"] = "clf"
    write(folder / "predictions.ndjson", rows)
    assert pick(folder) == 2
    assert "only for the stub" in capsys.readouterr().err
