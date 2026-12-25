"""model-release.yml: pinned actions, rights per job, timeouts, inputs and the clean-up (plan step 8)."""
import copy
import re
from pathlib import Path

import pytest
import yaml

PATH = Path(__file__).resolve().parents[2] / ".github" / "workflows" / "model-release.yml"
PINS = {
    "actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1",
    "actions/setup-python@6d4fd22b20465ccc0f7354476588e8df7c9ca0e0",
    "actions/attest@1e69f48acb82d1966a394da916b4c1698aa569d6",
}
RIGHTS = {
    "train": {"contents": "read", "id-token": "write", "attestations": "write"},
    "rebuild": {"contents": "read"},
    "release": {"contents": "read", "id-token": "write", "attestations": "read"},
}


def problems(flow):
    found = []
    if flow["permissions"] != {"contents": "read"}:
        found.append("top permissions")
    if flow["concurrency"] != {"group": "model-release", "cancel-in-progress": False}:
        found.append("concurrency")
    if set(flow[True]) != {"workflow_dispatch"}:  # YAML reads the key `on` as true
        found.append("only started by hand")
    if set(flow[True]["workflow_dispatch"]["inputs"]) != {"mode", "drill_set", "resume_from"}:
        found.append("inputs")
    if set(flow["jobs"]) != set(RIGHTS):
        return found + ["jobs"]
    for name, job in flow["jobs"].items():
        if job.get("permissions") != RIGHTS[name]:
            found.append(f"{name}: permissions")
        if "timeout-minutes" not in job or job.get("runs-on") != "ubuntu-24.04":
            found.append(f"{name}: timeout or runner")
        if "refs/heads/main" not in job.get("if", ""):
            found.append(f"{name}: not limited to main")
        for step in job["steps"]:
            if "uses" in step and step["uses"] not in PINS:
                found.append(f"{name}: unpinned action")
            if step.get("uses", "").startswith("actions/checkout") and \
                    step["with"].get("persist-credentials") is not False:
                found.append(f"{name}: persisted credentials")
            if re.search(r"\$\{\{", step.get("run", "")):
                found.append(f"{name}: expression inside a script")
    release = flow["jobs"]["release"]
    last = release["steps"][-1]
    if release.get("environment") != "ds-release":
        found.append("release: environment")
    if last.get("if") != "always()" or "jobs cleanup" not in last.get("run", ""):
        found.append("release: clean-up is not the last step")
    return found


def load():
    return yaml.safe_load(PATH.read_text(encoding="utf-8"))


def test_workflow():
    assert problems(load()) == []


@pytest.mark.parametrize("plant", [
    lambda f: f["jobs"]["release"]["steps"].pop(),
    lambda f: f["jobs"]["release"].pop("environment"),
    lambda f: f["jobs"]["rebuild"]["permissions"].update({"id-token": "write"}),
    lambda f: f["jobs"]["train"].pop("timeout-minutes"),
    lambda f: f["jobs"]["train"]["steps"][0].update({"uses": "actions/checkout@v7"}),
    lambda f: f["jobs"]["train"]["steps"].append({"run": "echo ${{ inputs.drill_set }}"}),
])
def test_a_planted_fault_is_found(plant):
    flow = copy.deepcopy(load())
    plant(flow)
    assert problems(flow)
