"""certificate-v1.json as the two tools write it on the stub, checked against contracts/certificate-v1.schema.json."""

import copy
import json
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator

from b18_certify import llm, run
from tools import pick_cutoffs

BRIEF = Path(__file__).resolve().parents[1]
STUB = BRIEF / "fixtures" / "stub"
SCHEMA = json.loads((BRIEF / "contracts" / "certificate-v1.schema.json").read_text(encoding="utf-8"))


def errors(certificate):
    return [error.message for error in Draft202012Validator(SCHEMA).iter_errors(certificate)]


def stub_llm_leg():
    """The stub holds no live run: every sample of a task is the answer of its label, or `abstain`."""
    tasks = {row["task_id"]: row["split"] for row in run.read_ndjson(STUB / "llm_tasks.ndjson")}
    labels = {row["task_id"]: row for row in run.read_ndjson(STUB / "llm_labels.ndjson")}
    rows = [{"task_id": task, "split": split, "arm": "llm", "trial_no": number,
             "pred": labels[task]["label_observed"] if number > 1 or index % 3 else "abstain", "p": None,
             "p_max": None, "taskset_sha256": "a" * 64, "model_id": "amazon.nova-lite-v1:0",
             "artefact_sha256": None, "config_hash": "b" * 64, "run_id": "made-up"}
            for index, (task, split) in enumerate(tasks.items()) for number in range(1, 5)]
    rules = [{**rows[0], "task_id": task, "split": split, "arm": "rules", "trial_no": 1, "pred": "queue_lag"}
             for task, split in tasks.items()]
    return llm.llm_leg(rows, labels, tasks, rules) | {"predictions_sha256": "c" * 64}


@pytest.fixture(scope="module")
def certificate(tmp_path_factory):
    out = tmp_path_factory.mktemp("certificate")
    inputs = ["--taskset-dir", str(STUB), "--predictions", str(STUB / "predictions.ndjson"), "--golden-ids",
              str(STUB / "golden-ids.txt"), "--n-golden", "12", "--plan",
              str(BRIEF / "plan" / "analysis-plan-v1.yaml"), "--source", "sim"]
    assert pick_cutoffs.main([*inputs, "--out", str(out / "cutoffs.json")]) == 0
    assert run.main([*inputs, "--cutoffs", str(out / "cutoffs.json"), "--policy", str(out / "policy.json"),
                     "--out-dir", str(out)]) == 0
    return json.loads((out / "certificate-v1.json").read_text(encoding="utf-8"))


def test_the_schema_is_valid():
    Draft202012Validator.check_schema(SCHEMA)


def test_model_leg_alone_and_with_the_llm_leg(certificate):
    assert errors(certificate) == []
    both = run.add_description_leg(certificate, stub_llm_leg())
    assert errors(json.loads(run.dump_json(both))) == []


@pytest.mark.parametrize("path, value", [
    (("legs", 0, "status"), "description"), (("legs", 1, "status"), "certificate"),
    (("legs", 0, "steps", 0, "k"), -1), (("legs", 1, "test", "task_id"), "50b94e51fabf4f25"),
    (("policy_sha256",), "short"), (("legs",), []),
])
def test_the_schema_refuses_a_planted_defect(certificate, path, value):
    bad = copy.deepcopy(run.add_description_leg(certificate, stub_llm_leg()))
    target = bad
    for name in path[:-1]:
        target = target[name]
    target[path[-1]] = value
    assert errors(bad)
