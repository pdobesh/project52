import hashlib
import json
import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

from b19_score import planfile

ROOT = Path(__file__).resolve().parents[1]
REAL = (ROOT / planfile.PLAN_REL).read_text(encoding="utf-8")


def test_hash_ignores_layout_and_sees_every_value():
    plan = planfile.parse_plan(REAL)
    digest = planfile.plan_sha256(plan)
    reordered = "# another comment\n" + yaml.safe_dump(plan, sort_keys=False, default_flow_style=True)
    assert planfile.plan_sha256(planfile.parse_plan(reordered)) == digest
    for change in (("call_cap", 1), ("plan_id", "plan-b19-v2")):
        assert planfile.plan_sha256({**plan, change[0]: change[1]}) != digest
    plan["budget"]["max_alarm_batches"] = 11
    assert planfile.plan_sha256(plan) != digest


def test_canonical_form_of_a_stored_example():
    plan = planfile.parse_plan("b: {y: 0.00025, x: 'é'}\na: [2, TO_FILL]\n")
    expected = "a:\n- 2\n- TO_FILL\nb:\n  x: é\n  y: 0.00025\n".encode("utf-8")
    assert planfile.canonical(plan) == expected
    assert planfile.plan_sha256(plan) == hashlib.sha256(expected).hexdigest()


def test_duplicate_key_is_an_error():
    with pytest.raises(planfile.PlanError):
        planfile.parse_plan("a: 1\nb: {c: 1, c: 2}\n")


def test_committed_plan_is_complete_and_an_empty_field_is_found():
    plan = planfile.parse_plan(REAL)
    assert planfile.problems(plan) == []
    plan["taskset"]["taskset_sha256"] = "TO_FILL"
    assert "unfilled field: taskset.taskset_sha256" in planfile.problems(plan)


def test_committed_file_is_canonical():
    data = (ROOT / planfile.PLAN_REL).read_bytes()
    assert hashlib.sha256(data).hexdigest() == planfile.plan_sha256(planfile.parse_plan(REAL))


def test_check_finds_a_file_that_is_not_canonical(repo):
    path = repo / planfile.PLAN_REL
    path.write_bytes(b"# comment\n" + path.read_bytes())
    plan = planfile.load_plan(path)
    assert planfile.problems(plan, repo) == ["the plan file is not in canonical form (command: format)"]


def test_draft_matrix_has_seven_expected_cells():
    cells = [v for row in planfile.parse_plan(REAL)["expectation"].values() for v in row.values()]
    assert len(cells) == 18 and cells.count("expected") == 7


def git(root, *args):
    subprocess.run(["git", "-C", str(root), "-c", "user.name=t", "-c", "user.email=t@example.com",
                    "-c", "commit.gpgsign=false", "-c", "tag.gpgsign=false", *args],
                   check=True, capture_output=True)


def save(root, plan):
    (root / planfile.PLAN_REL).write_bytes(planfile.canonical(plan))


@pytest.fixture
def repo(tmp_path):
    """A complete brief folder with fake artefacts in a fresh repository; no tag yet."""
    root = tmp_path / "brief-19"
    taskset = root / "fixtures/labsim/v1/stream-v1"
    taskset.mkdir(parents=True)
    (root / "plan").mkdir()
    (root / "b19_monitor").mkdir()
    (root / "b19_score").mkdir()
    plan = planfile.parse_plan(REAL)
    dgp = {"drift_types": {k: {"size": v} for k, v in plan["design"]["sizes"].items()}}
    (taskset / "dgp.yaml").write_text(json.dumps(dgp))
    (taskset / "SHA256SUMS").write_text("sums\n")
    for name in ("standin-model-v1", "reference-summary-v1", "thresholds-v1"):
        (root / "plan" / f"{name}.json").write_text(name)
    for name in planfile.DETECTOR_FILES:
        (root / name).write_text(f"# {name}\n")
    sha = planfile.file_sha256
    plan["taskset"].update(taskset_sha256=sha(taskset / "SHA256SUMS"), dgp_sha256=sha(taskset / "dgp.yaml"))
    plan["scorer"]["artefact_sha256"] = sha(root / "plan/standin-model-v1.json")
    plan["reference_sha256"] = sha(root / "plan/reference-summary-v1.json")
    plan["thresholds_sha256"] = sha(root / "plan/thresholds-v1.json")
    plan["detector_code"]["sha256"] = planfile.detector_sha256(planfile.DETECTOR_FILES, root)
    plan["calibration"]["configurations_tried"] = dict.fromkeys(planfile.MONITORS, 1)
    plan["design"].update(reference_error=0.2, error_after_concept_swap=0.36, error_after_unseen_class=0.36)
    save(root, plan)
    git(tmp_path, "init", "-q")
    git(tmp_path, "add", "-A")
    git(tmp_path, "commit", "-qm", "plan")
    return root


def tag(root, annotated=True, message=None):
    digest = planfile.plan_sha256(planfile.load_plan(root / planfile.PLAN_REL))
    if annotated:
        git(root, "tag", "-a", planfile.TAG, "-m", message or f"plan_sha256={digest}")
    else:
        git(root, "tag", planfile.TAG)
    return digest


def refused(root, match, split="drift"):
    with pytest.raises(planfile.PlanError, match=match):
        planfile.require_tag(split, root=root)


def test_complete_plan_and_annotated_tag_pass(repo):
    assert planfile.problems(planfile.load_plan(repo / planfile.PLAN_REL), repo) == []
    digest = tag(repo)
    assert planfile.require_tag(root=repo) == digest
    assert planfile.require_tag("control_b", root=repo) == digest


def test_free_and_unknown_splits(tmp_path):
    assert planfile.require_tag("control_a", root=tmp_path) is None
    assert planfile.require_tag("reference", root=tmp_path) is None
    refused(tmp_path, "unknown split", split="test")


def test_no_tag(repo):
    refused(repo, "git cat-file failed")


def test_lightweight_tag(repo):
    tag(repo, annotated=False)
    refused(repo, "not an annotated tag")


def test_message_without_the_hash(repo):
    tag(repo, message="plan")
    refused(repo, "does not carry the hash")


def test_tag_outside_the_history_of_head(repo):
    git(repo, "checkout", "-qb", "side")
    git(repo, "commit", "-qm", "side", "--allow-empty")
    tag(repo)
    git(repo, "checkout", "-q", "-")
    refused(repo, "git merge-base failed")


def test_plan_changed_after_the_tag(repo):
    tag(repo)
    plan = planfile.load_plan(repo / planfile.PLAN_REL)
    plan["budget"]["max_alarm_batches"] = 11
    save(repo, plan)
    refused(repo, "not the tagged plan")


@pytest.mark.parametrize("name", ["plan/thresholds-v1.json", "plan/standin-model-v1.json",
                                  "b19_monitor/detectors.py", "fixtures/labsim/v1/stream-v1/SHA256SUMS"])
def test_changed_file_after_the_tag(repo, name):
    tag(repo)
    (repo / name).write_text("changed\n")
    refused(repo, "does not match the files")


def test_scored_once_except_in_verification(repo):
    digest = tag(repo)
    (repo / "results").mkdir()
    (repo / planfile.RESULT_FILES[0]).write_text("{}\n")
    refused(repo, "not scored again")
    assert planfile.require_tag(verify=True, root=repo) == digest


def test_check_finds_missing_cell_and_wrong_size(repo):
    plan = planfile.load_plan(repo / planfile.PLAN_REL)
    del plan["expectation"]["class_mix"]["accuracy"]
    plan["design"]["sizes"]["covariate_shift"] = 0.4
    found = planfile.problems(plan, repo)
    assert "matrix cell missing or invalid: class_mix x accuracy" in found
    assert any(f.startswith("design.sizes.covariate_shift") for f in found)


def test_the_tag_record_holds_no_tagger(repo):
    from b19_score import tag_record

    tag(repo)
    record = tag_record.record(root=repo)
    assert set(record) == {"schema", "tag", "commit", "tagged_at", "plan_sha256"}
    assert "@" not in str(record) and record["tagged_at"].endswith("Z")
