"""teardown.sh before: the functions stay until the evidence they made is committed. Stand-ins for aws and gh,
a throwaway repository; nothing is destroyed and no account is asked.
"""

import os
import shutil
import subprocess
from pathlib import Path

import pytest

from b20_agent import view  # noqa: F401 - fails early when the path of the brief is not set

ROOT = Path(__file__).resolve().parents[2]
FILES = {
    "drills": ("detail/drills-local.ndjson", "detail/drills-lambda.ndjson"),
    "heavy": ("detail/drills-local-heavy.ndjson",),
    "smoke": ("b20-agent-smoke.ndjson", "detail/b20-agent-smoke-detail.ndjson"),
    "contrast": ("b20-agent-contrast.ndjson", "detail/b20-agent-detail.ndjson"),
}
ALL = [name for names in FILES.values() for name in names]

pytestmark = pytest.mark.skipif(os.name == "nt" or not shutil.which("bash") or not shutil.which("git"),
                                reason="needs bash and git on Linux")


def teardown(tmp_path, committed, *arguments, dirty=()):
    brief = tmp_path / "repo" / "brief-20"
    (brief / "tools").mkdir(parents=True)
    shutil.copy(ROOT / "tools" / "teardown.sh", brief / "tools")
    screening = brief / "results" / "detail" / "mutants-analysis-v1.ndjson"
    screening.parent.mkdir(parents=True)
    screening.write_text("{}\n", encoding="utf-8")
    for name in committed:
        (brief / "results" / name).write_text("{}\n", encoding="utf-8")
    env = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.com",
           "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.com", "GIT_CONFIG_GLOBAL": os.devnull}
    for command in (["init", "-q"], ["add", "."], ["commit", "-qm", "t"]):
        subprocess.run(["git", *command], cwd=brief.parent, env=env, check=True, capture_output=True)
    for name in dirty:
        (brief / "results" / name).write_text("{}\n", encoding="utf-8")
    for name, body in (("aws", "echo false"), ("gh", "exit 0")):
        (tmp_path / name).write_text(f"#!/bin/sh\n{body}\n", encoding="utf-8", newline="\n")
        (tmp_path / name).chmod(0o755)
    env.update(AWS_CLI=str(tmp_path / "aws"), GH=str(tmp_path / "gh"))
    return subprocess.run(["bash", str(brief / "tools" / "teardown.sh"), *arguments], env=env,
                          capture_output=True, text=True, timeout=60)


def test_screening_files_alone_are_not_the_evidence(tmp_path):
    done = teardown(tmp_path, [], "before")
    assert done.returncode == 1 and "destroy_stack" not in done.stdout
    assert all(f"brief-20/results/{name}" in done.stdout for name in ALL)


def test_all_the_files_pass(tmp_path):
    done = teardown(tmp_path, ALL, "before")
    assert done.returncode == 0, done.stdout + done.stderr
    assert "destroy_stack=20-sandbox" in done.stdout


@pytest.mark.parametrize("missing", ALL)
def test_each_file_is_required(tmp_path, missing):
    done = teardown(tmp_path, [n for n in ALL if n != missing], "before")
    assert done.returncode == 1 and missing in done.stdout


def test_a_file_that_is_not_committed_does_not_count(tmp_path):
    missing = "detail/drills-lambda.ndjson"
    done = teardown(tmp_path, [n for n in ALL if n != missing], "before", dirty=[missing])
    assert done.returncode == 1 and f"not committed or empty: brief-20/results/{missing}" in done.stdout


def test_a_group_that_never_ran_is_named_by_the_owner(tmp_path):
    done = teardown(tmp_path, [*FILES["drills"], *FILES["heavy"], *FILES["smoke"]],
                    "before", "--without", "contrast")
    assert done.returncode == 0, done.stdout + done.stderr
    assert "note: contrast not run" in done.stdout


def test_without_is_refused_when_the_group_has_a_file(tmp_path):
    done = teardown(tmp_path, ALL, "before", "--without", "contrast")
    assert done.returncode == 1 and "exists: commit it" in done.stdout


@pytest.mark.parametrize("arguments", [["before", "--without", "all"], ["before", "--without"],
                                       ["after", "--without", "heavy"], ["during"]])
def test_other_arguments_are_refused(tmp_path, arguments):
    assert teardown(tmp_path, ALL, *arguments).returncode == 2
