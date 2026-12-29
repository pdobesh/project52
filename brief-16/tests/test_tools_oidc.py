"""tools/oidc_env.sh with a stand-in for curl and the AWS CLI. No network, no AWS, no real token."""

from __future__ import annotations

import base64
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "tools" / "oidc_env.sh"
ACCOUNT = "1" * 12
SECRET = "not-a-real-secret"

pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="needs bash and POSIX file modes: run it in WSL")


def tool(folder: Path, name: str, body: str) -> None:
    path = folder / name
    path.write_text("#!/usr/bin/env bash\n" + body, encoding="utf-8", newline="\n")
    path.chmod(0o755)


def start(tmp_path: Path, *arguments: str, refuse: bool = False, **extra: str):
    claims = base64.urlsafe_b64encode(json.dumps({"sub": "repo:x:pull_request", "jti": "unique"}).encode()).decode().rstrip("=")
    answers = tmp_path / "answers"
    answers.mkdir()
    (answers / "token.json").write_text(json.dumps({"value": f"aa.{claims}.cc"}), encoding="utf-8")
    session = {"Credentials": {"AccessKeyId": "ID", "SecretAccessKey": SECRET, "SessionToken": "session"}}
    (answers / "session.json").write_text(json.dumps(session), encoding="utf-8")
    bin_folder = tmp_path / "bin"
    bin_folder.mkdir()
    tool(bin_folder, "curl", f'cat > /dev/null\nwhile [ $# -gt 0 ]; do if [ "$1" = -o ]; then cp "{answers}/token.json" "$2"; fi; shift; done\n')
    end = f'echo "denied for arn:aws:iam::{ACCOUNT}:role/x" >&2; exit 254' if refuse else f'cat "{answers}/session.json"'
    tool(bin_folder, "aws", f'printf "%s\\n" "$@" > "{tmp_path}/called"\n{end}\n')
    env = {
        "PATH": f"{bin_folder}{os.pathsep}{os.environ['PATH']}", "ACCOUNT_ID": ACCOUNT, "RUNNER_TEMP": str(tmp_path / "runner"),
        "GITHUB_ENV": str(tmp_path / "env"), "GITHUB_RUN_ID": "7", "GITHUB_RUN_ATTEMPT": "1",
        "ACTIONS_ID_TOKEN_REQUEST_URL": "https://token.invalid/?x=1", "ACTIONS_ID_TOKEN_REQUEST_TOKEN": "request", **extra,
    }
    (tmp_path / "runner").mkdir()
    return subprocess.run(["bash", str(SCRIPT), *arguments], env=env, capture_output=True, text=True)


@pytest.mark.parametrize(("arguments", "seconds"), [
    (["rl-ds-ci-plan"], "3600"), (["rl-ds-ci-eval", ""], "3600"), (["rl-ds-ci-eval", "21600"], "21600"), (["rl-ds-ci-drill", "900"], "900")])
def test_the_session_length_is_a_parameter(tmp_path, arguments, seconds):
    done = start(tmp_path, *arguments)
    assert done.returncode == 0, done.stderr
    called = (tmp_path / "called").read_text(encoding="utf-8").splitlines()
    assert called[called.index("--duration-seconds") + 1] == seconds
    assert called[called.index("--role-arn") + 1] == f"arn:aws:iam::{ACCOUNT}:role/rl/ds/{arguments[0]}"


@pytest.mark.parametrize("arguments", [
    [], ["rl-ds-operator"], ["rl-ds-ci-*"], ["rl-ds-ci-plan", "21600"], ["rl-ds-ci-eval", "21601"], ["rl-ds-ci-eval", "899"],
    ["rl-ds-ci-eval", "1h"], ["rl-ds-ci-plan", "3600", "x"]])
def test_another_role_or_a_longer_session_is_refused_before_a_token_is_asked(tmp_path, arguments):
    done = start(tmp_path, *arguments)
    assert done.returncode == 2
    assert not (tmp_path / "called").exists()


def test_claims_are_shown_and_secrets_are_not(tmp_path):
    done = start(tmp_path, "rl-ds-ci-plan")
    assert "sub = repo:x:pull_request" in done.stdout and "unique" not in done.stdout
    shown = [line for line in done.stdout.splitlines() if not line.startswith("::add-mask::")]
    assert SECRET not in "\n".join(shown) and ACCOUNT not in done.stdout + done.stderr
    assert SECRET not in (tmp_path / "env").read_text(encoding="utf-8")
    files = list((tmp_path / "runner" / "oidc").iterdir())
    assert [f.name for f in files] == ["credentials"]
    assert files[0].stat().st_mode & 0o777 == 0o600


def test_a_refused_role_still_shows_the_claims(tmp_path):
    done = start(tmp_path, "rl-ds-ci-apply", refuse=True)
    assert done.returncode == 1
    assert "sub = repo:x:pull_request" in done.stdout
    assert "<arn>" in done.stderr and ACCOUNT not in done.stderr


def test_a_stored_credential_in_the_job_is_refused(tmp_path):
    done = start(tmp_path, "rl-ds-ci-plan", AWS_PROFILE="x")
    assert done.returncode == 1 and not (tmp_path / "called").exists()


def test_claims_only_prints_the_claims_and_assumes_no_role(tmp_path):
    done = start(tmp_path, "--claims-only")
    assert done.returncode == 0, done.stderr
    assert "sub = repo:x:pull_request" in done.stdout and ACCOUNT not in done.stdout + done.stderr
    assert not (tmp_path / "called").exists() and not (tmp_path / "env").exists()
    assert list((tmp_path / "runner" / "oidc").iterdir()) == []


@pytest.mark.parametrize("arguments", [["--claims-only", "3600"], ["rl-ds-ci-holdout", "--claims-only"]])
def test_claims_only_takes_nothing_else(tmp_path, arguments):
    done = start(tmp_path, *arguments)
    assert done.returncode == 2 and not (tmp_path / "called").exists()
