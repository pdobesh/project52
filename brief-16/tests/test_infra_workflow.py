"""terraform.yml and its helpers: rights per job, pinned actions, the way of the saved plan, masking."""

import hashlib
import importlib.util
import json
import os
import re
import stat
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml

BRIEF = Path(__file__).resolve().parents[1]
ROOT = BRIEF.parent
TEXT = (ROOT / ".github/workflows/terraform.yml").read_text(encoding="utf-8")
WORKFLOW = yaml.safe_load(TEXT)
JOBS = WORKFLOW["jobs"]
STACKS = ["16-base", "17-serve", "18-decide", "19-monitor", "20-sandbox"]
DESTROYABLE = ["17-serve", "19-monitor", "20-sandbox"]
FAKE_ACCOUNT = "0" * 12


def load(name):
    spec = importlib.util.spec_from_file_location(f"ops_{name}", BRIEF / "ops" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


plan_store, plan_comment = load("plan_store"), load("plan_comment")


def commands(job):
    return "\n".join(step.get("run", "") for step in JOBS[job]["steps"])


# The workflow file


def test_every_stack_has_its_two_jobs():
    extra = {"build", "comment", "claims-ds", "denied-read-18"} | DESTROY
    assert set(JOBS) == extra | {f"{kind}-{s}" for kind in ("plan", "apply") for s in STACKS}
    assert " ".join(STACKS) in (BRIEF / "ops/stack.sh").read_text(encoding="utf-8")
    for stack in STACKS:
        for kind in ("plan", "apply"):
            assert JOBS[f"{kind}-{stack}"]["env"]["STACK"] == stack
            assert f"needs.plan-{stack}." in str(JOBS[f"apply-{stack}"])


def test_rights_of_the_jobs():
    assert WORKFLOW["permissions"] == {"contents": "read"}
    for name, job in JOBS.items():
        rights = job.get("permissions", {"contents": "read"})
        if name.startswith(("plan-", "apply-", "claims-", "destroy-", "denied-")):
            assert rights == {"contents": "read", "id-token": "write"}, name
        elif name == "comment":
            assert rights == {"contents": "read", "pull-requests": "write"}
        else:
            assert rights == {"contents": "read"}, name
        assert job["runs-on"] == "ubuntu-24.04" and job["timeout-minutes"] <= 50


def test_apply_only_from_main_through_the_environment():
    for name, job in JOBS.items():
        applies = "rl-ds-ci-apply" in commands(name)
        assert applies == (job.get("environment") == "ds"), name
        if applies:
            assert "github.ref == 'refs/heads/main'" in job["if"]
        if name.startswith("apply-"):
            assert "github.event_name != 'pull_request'" in job["if"]


def test_a_fork_gets_no_role():
    assert "head.repo.full_name == github.repository" in JOBS["plan-16-base"]["if"]
    for stack in STACKS[1:]:
        assert "needs.plan-16-base.result == 'success'" in JOBS[f"plan-{stack}"]["if"]


def test_triggers():
    triggers = WORKFLOW[True]  # YAML 1.1 reads the key `on` as true
    assert set(triggers) == {"pull_request", "push", "workflow_dispatch"}
    assert triggers["push"]["branches"] == ["main"]


def test_actions_are_pinned_as_in_the_lab_settings():
    settings = (ROOT / "docs/lab-settings.md").read_text(encoding="utf-8")
    used = set(re.findall(r"uses: (\S+)", TEXT))
    assert used and all(re.fullmatch(r"[\w./-]+@[0-9a-f]{40}", name) and f"`{name}`" in settings for name in used)
    assert TEXT.count("uses: actions/checkout") == TEXT.count("persist-credentials: false")


def test_no_expression_in_a_script_and_no_artifact():
    for name in JOBS:
        assert "${{" not in commands(name), name
    assert "upload-artifact" not in TEXT and "secrets: inherit" not in TEXT
    assert set(re.findall(r"secrets\.(\w+)", TEXT)) == {"ACCOUNT_ID"}


def test_order_of_the_steps():
    plan, apply = commands("plan-16-base"), commands("apply-16-base")
    for text, order in (
        (plan, ["packages.py build", "oidc_env.sh rl-ds-ci-plan", "stack.sh init", "stack.sh plan", "section",
                "plan_store.py put"]),
        (apply, ["packages.py build", "oidc_env.sh rl-ds-ci-apply", "plan_store.py get", "packages.py upload",
                 "stack.sh init", "stack.sh apply", "mask.py", "plan_store.py delete"]),
    ):
        places = [text.index(part) for part in order]
        assert places == sorted(places)
    assert "stack.sh plan" not in apply


def test_the_bootstrap_is_not_a_stack():
    done = subprocess.run(["bash", str(BRIEF / "ops/stack.sh"), "plan", "bootstrap"], capture_output=True, text=True)
    assert done.returncode == 1 and "unknown stack" in done.stderr


# The way to destroy a stack. The conditions of the jobs are evaluated, so a planted fault shows as a job that runs.


MAIN = "refs/heads/main"
ORDINARY = {f"{kind}-{stack}" for kind in ("plan", "apply") for stack in STACKS}
DESTROY = {f"{kind}-{stack}" for kind in ("destroy-plan", "destroy") for stack in DESTROYABLE}


def value_of(expression, context):
    """A GitHub expression with the operators and functions that terraform.yml uses."""
    text = " ".join(str(expression).removeprefix("${{").removesuffix("}}").split())

    def look_up(match):
        value = context
        for part in match.group(0).split("."):
            value = value.get(part) if isinstance(value, dict) else None
        return repr(value)

    parts = re.split(r"('[^']*')", text)  # strings stay as they are
    for number in range(0, len(parts), 2):
        part = re.sub(r"\b(?:github|needs|inputs)(?:\.[\w-]+)+", look_up, parts[number])
        part = part.replace("&&", " and ").replace("||", " or ")
        parts[number] = re.sub(r"!(?!=)", " not ", part).replace("cancelled()", "False")
    names = {"contains": lambda found, item: item in found, "fromJSON": json.loads, "__builtins__": {}}
    return eval("(" + "".join(parts) + ")", names)  # noqa: S307 - the text is our own workflow file


def jobs_that_run(event, ref=MAIN, workflow=WORKFLOW, fork=False, **inputs):
    """The jobs of one run when every step succeeds and every plan has changes."""
    repository = "someone/fork" if fork else "o/r"
    github = {"event_name": event, "ref": ref, "repository": "o/r"}
    if event == "pull_request":
        github["event"] = {"pull_request": {"head": {"repo": {"full_name": repository}}}}
    outputs = {"changes": "true", "deployed": json.dumps(STACKS)}
    results, waiting = {}, dict(workflow["jobs"])
    while waiting:
        name = next(n for n, job in waiting.items() if not set(needs_of(job)) & set(waiting))
        job = waiting.pop(name)
        needs = {n: results[n] for n in needs_of(job)}
        condition = job.get("if", "True")
        runs = bool(value_of(condition, {"github": github, "inputs": inputs, "needs": needs}))
        if "cancelled()" not in str(job.get("if", "")):  # without it GitHub adds success()
            runs = runs and all(n["result"] == "success" for n in needs.values())
        results[name] = {"result": "success" if runs else "skipped", "outputs": outputs if runs else {}}
    return {name for name, result in results.items() if result["result"] == "success"}


def needs_of(job):
    needs = job.get("needs", [])
    return [needs] if isinstance(needs, str) else needs


def destroy_findings(workflow):
    """What would let something be destroyed without the owner, or something else than DESTROYABLE."""
    found = []
    choice = workflow[True]["workflow_dispatch"]["inputs"]["destroy_stack"]
    if (choice["type"], choice["options"], choice["default"]) != ("choice", ["none", *DESTROYABLE], "none"):
        found.append("the input offers something else")
    destroying = set()
    for name, job in workflow["jobs"].items():
        text = json.dumps(job)
        if "plan-destroy" in text or name.startswith("destroy-") or "needs.destroy-plan" in text:
            destroying.add(name)
            stack = name.removeprefix("destroy-").removeprefix("plan-")
            if stack not in DESTROYABLE or job["env"].get("STACK") != stack:
                found.append(f"{name}: another stack")
            applies = "stack.sh apply" in text or "rl-ds-ci-apply" in text
            if applies and job.get("environment") != "ds":
                found.append(f"{name}: no approval")
            if applies and not (0 < text.find("plan_store.py get") < text.find("stack.sh apply")
                                and f"needs.destroy-plan-{stack}.outputs.plan_sha256" in text):
                found.append(f"{name}: not the approved plan")
        if re.search(r"terraform\S*\s[^\"]*destroy|inputs\.", json.dumps(job.get("steps"))):
            found.append(f"{name}: a destroy or an input in a step")
    runs = [("push", MAIN, {}), ("pull_request", "refs/pull/1/merge", {}), ("workflow_dispatch", MAIN, {}),
            ("workflow_dispatch", MAIN, {"destroy_stack": "none"}),
            ("workflow_dispatch", "refs/heads/other", {"destroy_stack": "20-sandbox"}),
            ("workflow_dispatch", MAIN, {"destroy_stack": "16-base"}),
            ("workflow_dispatch", "refs/heads/other", {"destroy_stack": "19-monitor"}),
            # An input cannot come with these events; the conditions must not rely on it.
            ("push", MAIN, {"destroy_stack": "20-sandbox"}),
            ("pull_request", "refs/pull/1/merge", {"destroy_stack": "20-sandbox"})]
    for event, ref, inputs in runs:
        for name in sorted(jobs_that_run(event, ref, workflow, **inputs) & destroying):
            found.append(f"{name}: runs on {event} of {ref} with {inputs}")
    return found


def test_which_jobs_run():
    assert jobs_that_run("push") == ORDINARY | {"build"}
    assert jobs_that_run("workflow_dispatch", claims_only=False, destroy_stack="none") == ORDINARY | {"build"}
    plans = {name for name in ORDINARY if name.startswith("plan-")}
    assert jobs_that_run("pull_request", "refs/pull/1/merge") == plans | {"build", "comment"}
    assert jobs_that_run("pull_request", "refs/pull/1/merge", fork=True) == {"build"}
    assert jobs_that_run("workflow_dispatch", "refs/heads/other") == {"build"}
    assert jobs_that_run("workflow_dispatch", claims_only=True, destroy_stack="none") == {"claims-ds"}


def test_the_denied_read_runs_alone_and_only_from_main():
    check = {"claims_only": False, "destroy_stack": "none", "denied_read": True}
    assert jobs_that_run("workflow_dispatch", **check) == {"denied-read-18"}
    assert jobs_that_run("workflow_dispatch", **{**check, "destroy_stack": "20-sandbox"}) == {"denied-read-18"}
    assert jobs_that_run("workflow_dispatch", "refs/heads/other", **check) == set()
    assert jobs_that_run("push") & {"denied-read-18"} == set()
    assert jobs_that_run("pull_request", "refs/pull/1/merge") & {"denied-read-18"} == set()
    assert "--version-id=\"$VERSION_ID\"" in commands("denied-read-18") and "VERSION_ID" in JOBS["denied-read-18"]["env"]
    checkout = JOBS["denied-read-18"]["steps"][0]
    assert re.fullmatch(r"[0-9a-f]{40}", checkout["with"]["ref"])  # reviewed code only, never the newest


def test_a_destroy_runs_alone():
    for stack in DESTROYABLE:
        jobs = {f"destroy-plan-{stack}", f"destroy-{stack}", "build"}
        assert jobs_that_run("workflow_dispatch", claims_only=False, destroy_stack=stack) == jobs
    assert jobs_that_run("workflow_dispatch", claims_only=False, destroy_stack="16-base") == {"build"}


def test_the_destroy_path_has_no_finding():
    assert destroy_findings(WORKFLOW) == []


def without(job, text, by="true"):
    assert text in job["if"]
    job["if"] = job["if"].replace(text, by)


def plant_another_option(w):
    w[True]["workflow_dispatch"]["inputs"]["destroy_stack"]["options"].append("16-base")


def plant_another_stack(w):
    w["jobs"]["destroy-20-sandbox"]["env"]["STACK"] = "16-base"


def plant_no_approval(w):
    del w["jobs"]["destroy-20-sandbox"]["environment"]


def plant_other_hash(w):
    w["jobs"]["destroy-20-sandbox"]["env"]["PLAN_SHA256"] = "${{ needs.build.outputs.sha256 }}"


def plant_other_event(w):
    for name in DESTROY:
        without(w["jobs"][name], "github.event_name == 'workflow_dispatch'", "True")


def plant_other_branch(w):
    for name in DESTROY:
        without(w["jobs"][name], "github.ref == 'refs/heads/main'", "True")


def plant_other_event_and_branch(w):
    # One of the two conditions alone still keeps a pull request out.
    plant_other_event(w)
    plant_other_branch(w)


def plant_any_value(w):
    for name in DESTROY:
        stack = w["jobs"][name]["env"]["STACK"]
        without(w["jobs"][name], f"inputs.destroy_stack == '{stack}'", "inputs.destroy_stack != 'none'")


def plant_input_in_a_script(w):
    w["jobs"]["destroy-plan-20-sandbox"]["steps"][-1]["run"] = "echo ${{ inputs.destroy_stack }}"


@pytest.mark.parametrize("plant,message", [
    (plant_another_option, "offers something else"), (plant_another_stack, "another stack"),
    (plant_no_approval, "no approval"), (plant_other_hash, "not the approved plan"),
    (plant_other_event, "runs on push"), (plant_other_event_and_branch, "runs on pull_request"),
    (plant_other_branch, "refs/heads/other"), (plant_any_value, "16-base"),
    (plant_input_in_a_script, "input in a step"),
])
def test_a_planted_fault_is_found(plant, message):
    workflow = yaml.safe_load(TEXT)
    plant(workflow)
    assert any(message in finding for finding in destroy_findings(workflow))


def test_order_of_the_destroy_steps():
    plan, destroy = commands("destroy-plan-20-sandbox"), commands("destroy-20-sandbox")
    for text, order in (
        (plan, ["oidc_env.sh rl-ds-ci-plan", "stack.sh plan-destroy", "plan_comment.py section", "plan_store.py put"]),
        (destroy, ["oidc_env.sh rl-ds-ci-apply", "plan_store.py get", "stack.sh apply", "mask.py",
                   "plan_store.py delete"]),
    ):
        places = [text.index(part) for part in order]
        assert places == sorted(places)


# stack.sh with a stand-in for Terraform


@pytest.fixture
def runner(tmp_path):
    """run(command, stack, code) calls stack.sh; the stand-in writes its arguments to calls.txt."""
    folder = tmp_path / "root/brief-16/infra/16-base"
    folder.mkdir(parents=True)
    (folder / "main.tf").write_text("", encoding="utf-8")
    tool = tmp_path / "bin/terraform"
    tool.parent.mkdir()
    tool.write_text(f'#!/usr/bin/env bash\necho "$*" >> "{tmp_path}/calls.txt"\necho noise\nexit "$CODE"\n',
                    encoding="utf-8")
    tool.chmod(tool.stat().st_mode | stat.S_IXUSR)

    def run(*arguments, code=0):
        env = dict(os.environ, PATH=f"{tool.parent}:{os.environ['PATH']}", CODE=str(code), RUNNER_TEMP=str(tmp_path),
                   GITHUB_OUTPUT=str(tmp_path / "output"), MASK_ACCOUNT_ID=FAKE_ACCOUNT, STACKS_ROOT=str(tmp_path / "root"))
        return subprocess.run(["bash", str(BRIEF / "ops/stack.sh"), *arguments], env=env, capture_output=True, text=True)

    run.folder = tmp_path
    return run


@pytest.mark.parametrize("code,output", [(0, "changes=false\n"), (2, "changes=true\n")])
def test_plan(runner, code, output):
    (runner.folder / "packages.tfvars.json").write_text("{}", encoding="utf-8")
    done = runner("plan", "16-base", code=code)
    assert done.returncode == 0 and "noise" not in done.stdout
    assert (runner.folder / "output").read_text() == output
    call = (runner.folder / "calls.txt").read_text()
    assert "-lock=false" in call and "-detailed-exitcode" in call and "-var-file=" in call


def test_a_failed_plan_gives_no_output(runner):
    done = runner("plan", "16-base", code=1)
    assert done.returncode == 1 and not (runner.folder / "output").exists()


def test_only_the_listed_stacks_get_a_destroy_plan(runner):
    done = runner("plan-destroy", "16-base", code=2)
    assert done.returncode == 1 and "only 17-serve 19-monitor 20-sandbox" in done.stderr
    assert not (runner.folder / "calls.txt").exists()
    folder = runner.folder / "root/brief-20/infra/20-sandbox"
    folder.mkdir(parents=True)
    (folder / "main.tf").write_text("", encoding="utf-8")
    assert runner("plan-destroy", "20-sandbox", code=2).returncode == 0
    assert " -destroy " in (runner.folder / "calls.txt").read_text()
    assert runner("plan-destroy", "bootstrap").returncode == 1


@pytest.mark.parametrize("stack", ["17-serve", "19-monitor", "20-sandbox"])
def test_a_retired_stack_is_not_planned_again_but_can_be_destroyed(runner, stack):
    folder = runner.folder / f"root/brief-{stack[:2]}/infra/{stack}"
    folder.mkdir(parents=True)
    (folder / "main.tf").write_text("", encoding="utf-8")
    done = runner("plan", stack, code=2)
    assert done.returncode == 0 and "retired" in done.stdout
    assert (runner.folder / "output").read_text() == "changes=false\n"
    assert not (runner.folder / "calls.txt").exists()
    assert runner("plan-destroy", stack, code=2).returncode == 0
    assert " -destroy " in (runner.folder / "calls.txt").read_text()


def test_18_decide_is_retired_but_only_the_owner_removes_it(runner):
    folder = runner.folder / "root/brief-18/infra/18-decide"
    folder.mkdir(parents=True)
    (folder / "main.tf").write_text("", encoding="utf-8")
    assert "retired" in runner("plan", "18-decide", code=2).stdout
    assert (runner.folder / "output").read_text() == "changes=false\n"
    assert runner("plan-destroy", "18-decide", code=2).returncode == 1
    assert not (runner.folder / "calls.txt").exists()


def test_an_ordinary_plan_destroys_nothing(runner):
    assert runner("plan", "16-base", code=2).returncode == 0
    assert "-destroy" not in (runner.folder / "calls.txt").read_text()


def test_init_and_stacks(runner):
    assert runner("init", "16-base").returncode == 0
    call = (runner.folder / "calls.txt").read_text()
    assert "key=project52/brief-16/16-base/terraform.tfstate" in call and "use_lockfile=true" in call
    assert json.loads(runner("deployed").stdout) == ["16-base"]
    assert runner("init", "17-serve").returncode == 1


# The saved plan


class FakeBucket:
    def __init__(self):
        self.objects = {}

    def __call__(self, command, **_):
        operation, key = command[2], command[command.index("--key") + 1]
        if operation == "put-object":
            self.objects[key] = Path(command[command.index("--body") + 1]).read_bytes()
        elif operation == "get-object":
            Path(command[-1]).write_bytes(self.objects[key])
        else:
            del self.objects[key]
        return SimpleNamespace(returncode=0, stdout="", stderr="")


@pytest.fixture
def stored(tmp_path):
    env = {"MASK_ACCOUNT_ID": FAKE_ACCOUNT, "GITHUB_RUN_ID": "7", "GITHUB_RUN_ATTEMPT": "1",
           "GITHUB_OUTPUT": str(tmp_path / "output")}
    plan, bucket = tmp_path / "tfplan", FakeBucket()
    plan.write_bytes(b"a plan")
    assert plan_store.main(["put", "--stack", "16-base", "--plan", str(plan)], env, bucket) == 0
    output = dict(line.split("=", 1) for line in (tmp_path / "output").read_text().splitlines())
    return SimpleNamespace(env=env, bucket=bucket, out=tmp_path / "fetched", **output)


def fetch(stored, stack="16-base", sha256=None):
    return plan_store.main(["get", "--stack", stack, "--key", stored.plan_key, "--sha256",
                            sha256 or stored.plan_sha256, "--out", str(stored.out)], stored.env, stored.bucket)


def test_the_plan_arrives_unchanged_and_is_deleted(stored):
    assert stored.plan_sha256 == hashlib.sha256(b"a plan").hexdigest()
    assert stored.plan_key.startswith("project52/plans/16-base/")
    assert fetch(stored) == 0 and stored.out.read_bytes() == b"a plan"
    assert plan_store.main(["delete", "--stack", "16-base", "--key", stored.plan_key], stored.env, stored.bucket) == 0
    assert stored.bucket.objects == {}


def test_a_replaced_plan_is_not_applied(stored, capsys):
    stored.bucket.objects[stored.plan_key] = b"another plan"
    assert fetch(stored) == 1 and not stored.out.exists()
    assert "nothing is applied" in capsys.readouterr().err


def test_the_plan_of_another_stack_is_refused(stored):
    assert fetch(stored, stack="17-serve") == 1
    assert fetch(stored, sha256="0" * 64) == 1


# The comment


def test_the_comment_is_masked_and_short():
    log = f'bucket = "rl-ds-runs-{FAKE_ACCOUNT}-eu-north-1"\n```\n' + "x" * 20_000 + "\nPlan: 3 to add, 1 to change, 0 to destroy.\n"
    full, short = plan_comment.section(log, FAKE_ACCOUNT)
    assert FAKE_ACCOUNT not in full + short
    assert short.startswith("**Plan: 3 to add, 1 to change, 0 to destroy.**")
    assert short.count("```") == 2 and len(short) < plan_comment.LIMIT + 300


def test_one_comment_for_all_stacks():
    text = plan_comment.body({
        "plan-16-base": {"result": "success", "outputs": {"comment": "**Plan: 1**"}},
        "plan-17-serve": {"result": "failure", "outputs": {}}, "plan-18-decide": {"result": "skipped", "outputs": {}},
    })
    assert "16-base: success" in text and "17-serve: failure" in text and "18-decide" not in text
    assert "No stack was planned" in plan_comment.body({})
