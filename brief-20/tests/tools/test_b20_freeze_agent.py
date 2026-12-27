"""The freeze tool: what it refuses, and that what it writes passes the check of the live run."""
import json
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))

import freeze_agent as tool  # noqa: E402
from evals import run_suite  # noqa: E402

PACKAGES = {"sandbox": "8" * 64, "analyst": "9" * 64}
SETS = {"agent-smoke": "1" * 64, "agent-contrast": "2" * 64}
HASHES = ["--sandbox-package-sha256", PACKAGES["sandbox"], "--analyst-package-sha256", PACKAGES["analyst"]]


@pytest.fixture
def freeze_path(tmp_path, monkeypatch):
    path = tmp_path / "agent-freeze-v1.json"
    monkeypatch.setattr(run_suite, "FREEZE_PATH", path)
    monkeypatch.setattr(tool, "task_sets", lambda config: dict(SETS))
    monkeypatch.setattr(tool, "repository_problems", lambda root, paths: [])
    return path


def test_written_freeze_holds_for_both_suites(freeze_path):
    assert tool.main(["write", *HASHES]) == 0
    config = run_suite.load_config()
    for suite, digest in SETS.items():
        assert run_suite.check_freeze(freeze_path, config, suite, digest)[1] == PACKAGES
    assert b"\r" not in freeze_path.read_bytes()
    assert tool.main(["check"]) == 0
    assert tool.main(["check", *HASHES]) == 0


def test_check_reports_what_differs(freeze_path, capsys):
    assert tool.main(["check"]) == 1
    assert "is missing" in capsys.readouterr().err
    tool.main(["write", *HASHES])
    assert tool.main(["check", "--analyst-package-sha256", "7" * 64]) == 1
    assert "analyst package" in capsys.readouterr().err
    stored = json.loads(freeze_path.read_text("utf-8"))
    stored["config_hash"]["agent-contrast"] = "0" * 64
    freeze_path.write_text(json.dumps(stored), "utf-8")
    assert tool.main(["check"]) == 1
    assert "agent-contrast" in capsys.readouterr().err
    freeze_path.write_text("{}", "utf-8")
    assert tool.main(["check"]) == 1


def test_an_earlier_freeze_is_not_overwritten(freeze_path):
    freeze_path.write_text("earlier", "utf-8")
    assert tool.main(["write", *HASHES]) == 2
    assert freeze_path.read_text("utf-8") == "earlier"
    assert tool.main(["write", "--replace", *HASHES]) == 0


@pytest.mark.parametrize("argv", [["write"], ["write", *HASHES[:2]], ["check", "--sandbox-package-sha256", "abc"]])
def test_bad_arguments(argv):
    with pytest.raises(SystemExit):
        tool.main(argv)


def test_repository_must_be_clean_and_after_the_tag(tmp_path):
    def git(*arguments):
        subprocess.run(["git", "-C", str(tmp_path), "-c", "user.name=t", "-c", "user.email=t@example.com",
                        "-c", "commit.gpgsign=false", "-c", "tag.gpgsign=false", *arguments],
                       check=True, capture_output=True)

    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "a.py").write_bytes(b"x = 1\n")
    git("init", "-q")
    git("add", "src/a.py")
    git("commit", "-q", "-m", "one")
    assert any("does not exist" in line for line in tool.repository_problems(tmp_path, ["src"]))
    git("tag", tool.PLAN_TAG)
    assert tool.repository_problems(tmp_path, ["src"]) == []
    (tmp_path / "src" / "b.py").write_bytes(b"y = 2\n")
    assert tool.repository_problems(tmp_path, ["src"]) == ["not committed: src/b.py"]


def test_covered_paths_exist():
    for name in tool.covered_paths(run_suite.load_config()):
        assert (tool.ROOT / name).exists(), name
