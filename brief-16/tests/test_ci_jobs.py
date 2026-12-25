"""The scripts behind ci.yml: which brief runs, what an offline job may see, the summary, the Terraform roots."""

import os
import re
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml

BRIEF = Path(__file__).resolve().parents[1]
ROOT = BRIEF.parent
sys.path.insert(0, str(BRIEF / "ci"))

import brief_job
import summary
import terraform_checks

START = ["brief-17/BRIEF.md", "brief-17/PLAN.md"]
CI = yaml.safe_load((ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8"))


def job(files, argv=("17",), environ=None, code=0, installed=()):
    calls = []

    def run(command, cwd, env):
        calls.append((command, cwd, env))
        return SimpleNamespace(returncode=code)

    result = brief_job.main(list(argv), root=ROOT, files=files, environ=environ or {}, run=run,
                            find_spec=lambda name: name in installed)
    return result, calls


def test_brief_with_only_a_plan_has_not_started(capsys):
    assert job(START) == (0, [])
    assert "not started" in capsys.readouterr().out


@pytest.mark.parametrize("files", [START + ["brief-17/README.md"], START + ["brief-17/ci/check.py"], []])
def test_started_brief_without_script_fails(files):
    assert job(files) == (1, [])


def test_script_runs_in_the_folder_of_the_brief():
    result, calls = job(START + ["brief-17/ci/offline.sh"], environ={"HOME": "x"})
    assert result == 0
    assert calls == [(["bash", "ci/offline.sh"], ROOT / "brief-17", {"HOME": "x"})]


def test_failure_of_the_script_is_a_failure():
    assert job(START + ["brief-17/ci/offline.sh"], code=75)[0] == 1


@pytest.mark.parametrize("environ, installed", [
    ({"AWS_PROFILE": "x"}, ()), ({"ACTIONS_ID_TOKEN_REQUEST_URL": "x"}, ()), ({}, ("boto3",)),
])
def test_offline_job_with_aws_does_not_start(environ, installed):
    assert job(START + ["brief-17/ci/offline.sh"], environ=environ, installed=installed) == (1, [])


def test_heavy_gets_its_shard():
    files = START + ["brief-17/ci/offline.sh", "brief-17/ci/heavy.sh"]
    result, calls = job(files, ("17", "--heavy", "--shard", "2/8"))
    assert result == 0 and calls[0][0] == ["bash", "ci/heavy.sh"] and calls[0][2] == {"SHARD": "2/8"}


@pytest.mark.parametrize("text", ["0/8", "9/8", "1", "1/8; echo x"])
def test_wrong_shard_is_refused(text):
    with pytest.raises(SystemExit):
        job(START + ["brief-17/ci/heavy.sh"], ("17", "--heavy", "--shard", text))


def results(**changes):
    return {name: {"result": changes.get(name, "success")} for name in summary.EXPECTED}


def test_summary_is_green_only_when_all_succeeded():
    assert summary.problems(results()) == []


@pytest.mark.parametrize("result", ["skipped", "cancelled", "failure"])
def test_summary_fails(result):
    assert summary.problems(results(guards=result)) == [f"guards: {result}"]


def test_summary_misses_a_job():
    needs = results()
    del needs["guards"]
    assert summary.problems(needs)


def test_summary_and_workflow_name_the_same_jobs():
    assert set(CI["jobs"]["ci"]["needs"]) == summary.EXPECTED


def test_terraform_installer_has_the_pinned_version():
    script = (BRIEF / "ci/install_terraform.sh").read_text(encoding="utf-8")
    version = (ROOT / ".terraform-version").read_text(encoding="utf-8").strip()
    assert f'version="{version}"' in script
    assert re.search(r'^sha256="[0-9a-f]{64}"$', script, re.M)
    assert "sha256sum --check" in script


@pytest.mark.parametrize("name", ["offline.sh", "heavy.sh", "install.sh", "install_terraform.sh"])
def test_shell_scripts_parse(name):
    data = (BRIEF / "ci" / name).read_bytes()
    assert b"\r" not in data
    assert subprocess.run(["bash", "-n"], input=data).returncode == 0


@pytest.mark.parametrize(("brief", "own", "wanted"), [
    ("19", False, "brief-16"), ("19", True, "brief-19"), ("17", False, None),
])
def test_install_takes_only_a_lock_with_hashes(tmp_path, brief, own, wanted):
    (tmp_path / "brief-16/ci").mkdir(parents=True)
    (tmp_path / "brief-16/ci/install.sh").write_bytes((BRIEF / "ci/install.sh").read_bytes())
    (tmp_path / "brief-16/requirements.txt").write_bytes(b"")
    if own:
        (tmp_path / f"brief-{brief}").mkdir()
        (tmp_path / f"brief-{brief}/requirements.txt").write_bytes(b"")
    (tmp_path / "bin").mkdir()
    (tmp_path / "bin/python").write_bytes(b'#!/bin/sh\necho "$*"\n')
    (tmp_path / "bin/python").chmod(0o755)
    done = subprocess.run(["bash", str(tmp_path / "brief-16/ci/install.sh"), brief], capture_output=True, text=True,
                          env=dict(os.environ, PATH=f"{tmp_path / 'bin'}{os.pathsep}{os.environ['PATH']}"), check=True)
    if wanted is None:
        assert done.stdout == f"brief-{brief}: no requirements.txt\n"
    else:
        lock = tmp_path / wanted / "requirements.txt"
        assert done.stdout.strip() == f"-m pip install --disable-pip-version-check --require-hashes --no-deps -r {lock}"


def test_the_lab_lock_holds_what_brief_19_needs():
    text = (BRIEF / "requirements.txt").read_text(encoding="utf-8").lower()
    for name in ("jsonschema", "numpy", "pytest", "pyyaml", "scipy"):
        assert re.search(rf"^{name}==\S+ \\\n\s+--hash=sha256:", text, re.M), name
    assert "boto" not in text


STACK = "brief-17/infra/17-serve"
GOOD = [f"{STACK}/main.tf", f"{STACK}/.terraform.lock.hcl", f"{STACK}/tests/a.tftest.hcl"]


def terraform(files, failing=None):
    calls = []

    def run(command, cwd):
        calls.append((command[1], cwd.relative_to(ROOT).as_posix()))
        return SimpleNamespace(returncode=int(command[1] == failing))

    return terraform_checks.main([], repo=ROOT, files=files, run=run), calls


def test_all_checks_of_a_root():
    code, calls = terraform(GOOD)
    assert code == 0
    assert calls == [("fmt", "brief-17"), ("init", STACK), ("validate", STACK), ("test", STACK)]


@pytest.mark.parametrize("missing", GOOD[1:])
def test_root_without_lock_or_test_fails(missing):
    assert terraform([f for f in GOOD if f != missing])[0] == 1


@pytest.mark.parametrize("command", ["fmt", "init", "validate", "test"])
def test_failed_terraform_command_fails_the_job(command):
    assert terraform(GOOD, failing=command)[0] == 1


def test_terraform_file_outside_a_root_fails():
    assert terraform(GOOD + ["brief-17/other/main.tf"])[0] == 1


def test_init_never_touches_the_backend_or_the_lock():
    first = terraform_checks.commands(STACK)[0]
    assert first[:3] == ["init", "-backend=false", "-lockfile=readonly"]
