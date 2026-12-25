"""The proposed workflow handover/holdout-score.yml, and the copy in .github/ once it is there."""
import copy
import re
from pathlib import Path

import pytest
import yaml

BRIEF = Path(__file__).resolve().parents[1]
ROOT = BRIEF.parent
PROPOSAL = BRIEF / "handover" / "holdout-score.yml"
LIVE = ROOT / ".github" / "workflows" / "holdout-score.yml"
SETTINGS = ROOT / "docs" / "lab-settings.md"
MAIN_ONLY = "github.ref == 'refs/heads/main'"


def load(path):
    # BaseLoader keeps `on` a string; every value is text.
    return yaml.load(path.read_text(encoding="utf-8"), Loader=yaml.BaseLoader)


def pinned_actions():
    return set(re.findall(r"`(actions/[a-z-]+@[0-9a-f]{40})`", SETTINGS.read_text(encoding="utf-8")))


def problems(flow, allowed) -> list[str]:
    """Rules of docs/lab-settings.md and of the custody."""
    found = []
    if set(flow["on"]) != {"workflow_dispatch"}:
        found.append("started by something else than the owner")
    if flow["permissions"] != {"contents": "read"}:
        found.append("permissions at the top")
    if flow["concurrency"] != {"group": "holdout-score", "cancel-in-progress": "false"}:
        found.append("two runs at once, or a run that can be cancelled")
    for name, job in flow["jobs"].items():
        scoring = name == "score"
        if job["runs-on"] != "ubuntu-24.04" or not int(job.get("timeout-minutes", 0)) or job.get("if") != MAIN_ONLY:
            found.append(f"{name}: runner, time limit or branch")
        if (job.get("permissions", {}).get("id-token") == "write") != scoring:
            found.append(f"{name}: id-token")
        if (job.get("environment") == "ds-holdout") != scoring:
            found.append(f"{name}: environment")
        if "strategy" in job or "continue-on-error" in str(job):
            found.append(f"{name}: matrix or ignored failure")
        if job.get("defaults", {}).get("run", {}).get("shell") != "bash":
            found.append(f"{name}: without pipefail")  # `shell: bash` is what turns it on
        for step in job["steps"]:
            run, action = step.get("run", ""), step.get("uses")
            if action and action not in allowed:
                found.append(f"{name}: action {action}")
            if action and "checkout" in action and step.get("with", {}).get("persist-credentials") != "false":
                found.append(f"{name}: checkout keeps the token")
            if "${{" in run:
                found.append(f"{name}: an expression inside a command")
            if not scoring and "secrets." in str(step):
                found.append(f"{name}: a secret")
            if "oidc_env.sh" in run:
                mode = "claims" if "--claims-only" in run else "score"
                if step.get("if") != f"inputs.mode == '{mode}'":
                    found.append(f"{name}: a role in the wrong mode")
                if mode == "score" and not run.strip().endswith("oidc_env.sh rl-ds-ci-holdout"):
                    found.append(f"{name}: another role")
            if "holdout.score score" in run and (
                    step.get("if") != "inputs.mode == 'score'" or "tools/mask.py" not in run):
                found.append(f"{name}: scoring in the wrong mode or without the mask")
    if flow["jobs"]["score"].get("needs") != "precheck":
        found.append("the owner would approve before the checks")
    return found


@pytest.fixture
def allowed():
    if not SETTINGS.is_file():
        pytest.skip("no docs/lab-settings.md")
    actions = pinned_actions()
    assert actions
    return actions


def test_the_proposal_follows_the_rules(allowed):
    assert problems(load(PROPOSAL), allowed) == []


def _step(flow, text):
    return next(s for job in flow["jobs"].values() for s in job["steps"] if text in s.get("run", ""))


@pytest.mark.parametrize("change", [
    lambda f: f["on"].update(push={}),
    lambda f: f["permissions"].update({"id-token": "write"}),
    lambda f: f["concurrency"].update({"cancel-in-progress": "true"}),
    lambda f: f["jobs"]["precheck"].update(permissions={"id-token": "write"}),
    lambda f: f["jobs"]["score"].pop("environment"),
    lambda f: f["jobs"]["score"].pop("needs"),
    lambda f: f["jobs"]["score"].pop("timeout-minutes"),
    lambda f: f["jobs"]["score"].pop("defaults"),
    lambda f: f["jobs"]["score"].update(strategy={"matrix": {}}),
    lambda f: f["jobs"]["score"]["steps"][0]["with"].clear(),
    lambda f: f["jobs"]["score"]["steps"].append({"uses": "actions/upload-artifact@" + "0" * 40}),
    lambda f: _step(f, "rl-ds-ci-holdout").pop("if"),
    lambda f: _step(f, "rl-ds-ci-holdout").update(run="bash tools/oidc_env.sh rl-ds-ci-eval"),
    lambda f: _step(f, "--claims-only").update({"if": "inputs.mode == 'score'"}),
    lambda f: _step(f, "holdout.score score").update(run="python -m holdout.score score"),
    lambda f: _step(f, "score precheck").update(run="python -m holdout.score precheck ${{ inputs.policy_sha256 }}"),
])
def test_a_broken_workflow_is_found(allowed, change):
    flow = copy.deepcopy(load(PROPOSAL))
    change(flow)
    assert problems(flow, allowed)


def test_the_default_mode_reads_nothing():
    inputs = load(PROPOSAL)["on"]["workflow_dispatch"]["inputs"]
    assert set(inputs) == {"mode", "artefact_sha256", "policy_sha256"}
    assert inputs["mode"]["default"] == "claims" and inputs["mode"]["options"] == ["claims", "score"]


def test_the_live_workflow_is_the_proposal():
    if not LIVE.is_file():
        pytest.skip("holdout-score.yml waits for the owner's approval")
    assert load(LIVE) == load(PROPOSAL)


def test_the_claims_mode_is_supported_by_the_shared_tool():
    tool = ROOT / "tools" / "oidc_env.sh"
    if not tool.is_file() or "--claims-only" not in tool.read_text(encoding="utf-8"):
        pytest.skip("Brief 16 has not added --claims-only to tools/oidc_env.sh yet")
