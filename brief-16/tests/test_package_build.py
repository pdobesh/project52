"""brief-16/ops/packages.py: the same bytes twice, the size limit, a clean environment, the upload."""

import base64
import hashlib
import importlib.util
import json
import os
import subprocess
import zipfile
from pathlib import Path
from types import SimpleNamespace

import pytest

BRIEF = Path(__file__).resolve().parents[1]
FAKE_ACCOUNT = "0" * 12


def load(name):
    spec = importlib.util.spec_from_file_location(f"ops_{name}", BRIEF / "ops" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


packages = load("packages")

GOOD_SCRIPT = f"""#!/usr/bin/env bash
set -euo pipefail
python3 "{(BRIEF / 'ops/packages.py').as_posix()}" zip src "$1/trial.zip"
"""


def trial_repository(root, script=GOOD_SCRIPT, variable=True):
    brief = root / "brief-17"
    (brief / "tools").mkdir(parents=True)
    (brief / "infra/17-serve").mkdir(parents=True)
    (brief / "src/pkg").mkdir(parents=True)
    (brief / "src/pkg/handler.py").write_text("def handler(event, context):\n    return event\n", encoding="utf-8")
    (brief / "src/a.txt").write_text("a\n", encoding="utf-8")
    text = 'variable "package_keys" {\n  type = map(string)\n}\n' if variable else "locals {}\n"
    (brief / "infra/17-serve/main.tf").write_text(text, encoding="utf-8")
    (brief / "tools/build_package.sh").write_text(script, encoding="utf-8", newline="\n")
    return root


def test_two_builds_of_a_trial_package_have_the_same_hash(tmp_path):
    root = trial_repository(tmp_path / "repo")
    first = packages.build("17-serve", tmp_path / "one", root)
    for number, path in enumerate(sorted((root / "brief-17/src").rglob("*"))):
        os.utime(path, (1_700_000_000 + number, 1_700_000_000 + number))  # another checkout, other times
    second = packages.build("17-serve", tmp_path / "two", root)
    assert first == second and list(first) == ["trial"]
    assert (tmp_path / "one/trial.zip").read_bytes() == (tmp_path / "two/trial.zip").read_bytes()
    assert packages.build_twice("17-serve", root) == first


def test_changed_code_gives_another_hash(tmp_path):
    root = trial_repository(tmp_path / "repo")
    first = packages.build("17-serve", tmp_path / "one", root)
    (root / "brief-17/src/a.txt").write_text("b\n", encoding="utf-8")
    assert packages.build("17-serve", tmp_path / "two", root) != first


def test_a_build_that_changes_every_time_is_refused(tmp_path):
    script = GOOD_SCRIPT.replace("set -euo pipefail", "set -euo pipefail\nhead -c 16 /dev/urandom > src/noise")
    root = trial_repository(tmp_path / "repo", script)
    with pytest.raises(packages.PackageError, match="differ"):
        packages.build_twice("17-serve", root)


def test_the_build_script_sees_no_token_and_no_credentials(tmp_path):
    script = GOOD_SCRIPT + 'for name in $(compgen -e); do echo "$name"; done > "$1/names.txt"\n'
    root = trial_repository(tmp_path / "repo", script)
    environment = dict(os.environ, ACTIONS_ID_TOKEN_REQUEST_TOKEN="x", GH_TOKEN="x", AWS_REGION="x")
    packages.build("17-serve", tmp_path / "out", root, environment)
    names = (tmp_path / "out/names.txt").read_text(encoding="utf-8").split()
    assert "PATH" in names
    assert not [name for name in names if name.startswith(("AWS_", "ACTIONS_", "GH_", "GITHUB_"))]


def test_the_unpacked_size_is_limited(tmp_path):
    path = tmp_path / "trial.zip"
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("zeros", b"\0" * 1000)
    assert path.stat().st_size < 1000
    assert packages.check_zip(path, limit=1000)
    with pytest.raises(packages.PackageError, match="1000 bytes unpacked"):
        packages.check_zip(path, limit=999)
    assert packages.MAX_UNPACKED == 250 * 1024 * 1024


def test_a_path_outside_the_package_is_refused(tmp_path):
    path = tmp_path / "trial.zip"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("../evil.py", "x")
    with pytest.raises(packages.PackageError, match="outside"):
        packages.check_zip(path)


@pytest.mark.parametrize("script,variable,message", [
    ("exit 3\n", True, "code 3"), ("true\n", True, "no zip"), (GOOD_SCRIPT, False, "package_keys"),
    ('echo x > "$1/trial.zip"\n', True, "not a zip"),
])
def test_a_bad_build_is_refused(tmp_path, script, variable, message):
    root = trial_repository(tmp_path / "repo", script, variable)
    with pytest.raises(packages.PackageError, match=message):
        packages.build("17-serve", tmp_path / "out", root)


def test_the_jobs_agree_on_the_hashes(tmp_path):
    root = trial_repository(tmp_path / "repo")
    env = dict(os.environ, RUNNER_TEMP=str(tmp_path / "a"), GITHUB_OUTPUT=str(tmp_path / "output"))
    (tmp_path / "a").mkdir()
    assert packages.main(["build-all"], env, root) == 0
    env["PACKAGES"] = (tmp_path / "output").read_text(encoding="utf-8").strip().removeprefix("packages=")
    sha256 = json.loads(env["PACKAGES"])["17-serve"]["trial"]
    assert packages.main(["build", "--stack", "17-serve"], env, root) == 0
    inputs = json.loads((tmp_path / "a/packages.tfvars.json").read_text(encoding="utf-8"))
    assert inputs == {"package_keys": {"trial": f"packages/17-serve/{sha256}.zip"}}

    env.update(RUNNER_TEMP=str(tmp_path / "b"), PACKAGES=json.dumps({"17-serve": {"trial": "0" * 64}}))
    (tmp_path / "b").mkdir()
    assert packages.main(["build", "--stack", "17-serve"], env, root) == 1
    assert not (tmp_path / "b/packages.tfvars.json").exists()


def test_a_stack_that_takes_one_hash_and_the_plan_hash(tmp_path):
    # The shape of 19-monitor: a zip named after its stack, package_sha256 and plan_sha256, no package_keys.
    root = trial_repository(tmp_path / "repo", GOOD_SCRIPT.replace("trial.zip", "17-serve.zip"))
    (root / "brief-17/infra/17-serve/main.tf").write_text(
        'variable "package_sha256" {\n  type = string\n}\nvariable "plan_sha256" {\n  type = string\n}\n',
        encoding="utf-8")
    env = dict(os.environ, RUNNER_TEMP=str(tmp_path / "a"), GITHUB_OUTPUT=str(tmp_path / "output"))
    (tmp_path / "a").mkdir()
    assert packages.main(["build-all"], env, root) == 0
    env["PACKAGES"] = (tmp_path / "output").read_text(encoding="utf-8").strip().removeprefix("packages=")
    sha256 = json.loads(env["PACKAGES"])["17-serve"]["17-serve"]
    assert packages.main(["build", "--stack", "17-serve"], env, root) == 1  # no analysis plan to hash
    assert not (tmp_path / "a/packages.tfvars.json").exists()

    (root / "brief-17/plan").mkdir()
    (root / "brief-17/plan/analysis-plan-v1.yaml").write_bytes(b"a: 1\n")
    env["RUNNER_TEMP"] = str(tmp_path / "b")
    (tmp_path / "b").mkdir()
    assert packages.main(["build", "--stack", "17-serve"], env, root) == 0
    inputs = json.loads((tmp_path / "b/packages.tfvars.json").read_text(encoding="utf-8"))
    assert inputs == {"package_sha256": sha256, "plan_sha256": hashlib.sha256(b"a: 1\n").hexdigest()}

    (root / "brief-17/tools/build_package.sh").write_text(
        GOOD_SCRIPT + GOOD_SCRIPT.splitlines()[-1].replace("trial.zip", "other.zip") + "\n", encoding="utf-8",
        newline="\n")
    with pytest.raises(packages.PackageError, match="wrote 2 zips"):
        packages.build("17-serve", tmp_path / "two", root)


def test_a_stack_without_packages(tmp_path):
    root = trial_repository(tmp_path / "repo")
    (root / "brief-17/tools/build_package.sh").unlink()
    assert packages.build("17-serve", tmp_path / "out", root) == {}


class FakeS3:
    def __init__(self, put_error="", stored=""):
        self.calls, self.put_error, self.stored = [], put_error, stored

    def __call__(self, command, **_):
        self.calls.append(command)
        if command[2] == "put-object":
            return SimpleNamespace(returncode=254 if self.put_error else 0, stdout="", stderr=self.put_error)
        return SimpleNamespace(returncode=0, stdout=self.stored + "\n", stderr="")


@pytest.fixture
def zipped(tmp_path):
    source = tmp_path / "src"
    source.mkdir()
    (source / "a.py").write_text("pass\n", encoding="utf-8")
    return tmp_path, packages.zip_folder(source, tmp_path / "trial.zip")


def test_upload_never_overwrites(zipped):
    folder, sha256 = zipped
    checksum = base64.b64encode(bytes.fromhex(sha256)).decode()
    env = {"MASK_ACCOUNT_ID": FAKE_ACCOUNT}
    fake = FakeS3()
    packages.upload("17-serve", folder, {"trial": sha256}, env, fake)
    (command,) = fake.calls
    assert command[command.index("--key") + 1] == f"packages/17-serve/{sha256}.zip"
    assert command[command.index("--if-none-match") + 1] == "*"
    assert command[command.index("--checksum-sha256") + 1] == checksum

    there = "An error occurred (PreconditionFailed) when calling the PutObject operation"
    packages.upload("17-serve", folder, {"trial": sha256}, env, FakeS3(there, checksum))
    with pytest.raises(packages.PackageError, match="could not be confirmed"):
        packages.upload("17-serve", folder, {"trial": sha256}, env, FakeS3(there, "other"))
    with pytest.raises(packages.PackageError, match="failed"):
        packages.upload("17-serve", folder, {"trial": sha256}, env, FakeS3("AccessDenied"))


def test_upload_of_another_zip_is_refused(zipped):
    folder, _ = zipped
    fake = FakeS3()
    with pytest.raises(packages.PackageError, match="not the package"):
        packages.upload("17-serve", folder, {"trial": "0" * 64}, {"MASK_ACCOUNT_ID": FAKE_ACCOUNT}, fake)
    assert fake.calls == []


def test_command_line_zip(zipped):
    folder, sha256 = zipped
    done = subprocess.run(["python3", str(BRIEF / "ops/packages.py"), "zip", str(folder / "src"), str(folder / "b.zip")],
                          capture_output=True, text=True, check=True)
    assert done.stdout.strip() == sha256
