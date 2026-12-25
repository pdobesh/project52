"""The decisions of the owner's tool for the bootstrap, as pure functions. The tool itself is never run here:
no Terraform, no git, no AWS, no profile."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("owner_tool", ROOT / "tools" / "apply.py")
tool = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tool)


def plan(*actions: str) -> dict:
    return {"resource_changes": [{"address": f"r[{n}]", "change": {"actions": a.split("+")}} for n, a in enumerate(actions)]}


def test_only_the_bootstrap_and_everything_it_reads():
    assert set(tool.MODULES) == {"bootstrap"}
    assert tool.MODULES["bootstrap"]["reads"] == [f"brief-{n}/bootstrap" for n in range(16, 21)]
    assert (tool.REPOSITORY / tool.MODULES["bootstrap"]["folder"] / "roles.tf").is_file()


def test_the_plan_is_counted():
    summary = tool.summarize(plan("create", "no-op", "read", "update", "delete", "delete+create", "forget"))
    assert summary == {"create": ["r[0]"], "update": ["r[3]"], "replace": ["r[5]", "r[6]"], "destroy": ["r[4]"]}


@pytest.mark.parametrize("actions", ["delete", "delete+create", "create+delete", "forget"])
def test_a_destroying_plan_needs_the_flag(actions):
    assert tool.plan_problem(tool.summarize(plan(actions)), allow_destroy=False)
    assert tool.plan_problem(tool.summarize(plan(actions)), allow_destroy=True) is None
    assert tool.plan_problem(tool.summarize(plan("create", "update")), allow_destroy=False) is None


def test_the_read_only_identity_is_refused():
    assert tool.identity_problem({"Arn": "arn:aws:iam::<ACCT>:user/claude-ro"}, "owner")
    assert tool.identity_problem({"Arn": "arn:aws:iam::<ACCT>:user/owner"}, "claude-ro")
    assert tool.identity_problem({"Arn": "arn:aws:iam::<ACCT>:user/owner"}, "owner") is None


def test_the_environment_cannot_choose_the_identity_or_the_arguments():
    leftovers = {"Path": "x", "AWS_PROFILE": "other", "AWS_ENDPOINT_URL": "x", "TF_CLI_ARGS": "-x", "TF_LOG": "TRACE"}
    assert tool.clean_environment(leftovers, "owner") == {"Path": "x", "TF_IN_AUTOMATION": "1", "AWS_PROFILE": "owner"}
    assert "AWS_PROFILE" not in tool.clean_environment(leftovers, None)


@pytest.mark.parametrize("arguments", [["bootstrap"], ["bootstrap", "--prof", "x"], ["16-base", "--profile", "x"]])
def test_the_profile_is_required_and_never_abbreviated(arguments):
    with pytest.raises(SystemExit):
        tool.parser().parse_args(arguments)
    assert tool.parser().parse_args(["bootstrap", "--profile", "x"]).plan_only is False


def git(**answers):
    values = {"rev-parse --abbrev-ref HEAD": "main", "status": "", "fetch": "", "rev-parse HEAD": "a", "rev-parse origin/main": "a", **answers}
    return lambda *a: values[a[0] if a[0] in ("status", "fetch") else " ".join(a)]


@pytest.mark.parametrize("answers", [{"rev-parse --abbrev-ref HEAD": "other"}, {"status": " M x"}, {"rev-parse origin/main": "b"}])
def test_only_merged_code(answers):
    assert tool.git_problem(["x"], git()) is None
    assert tool.git_problem(["x"], git(**answers))


def test_the_state_key(tmp_path):
    folder = tmp_path / "bootstrap"
    folder.mkdir()
    assert "missing" in tool.backend_problem(folder)
    file = folder / "backend.hcl"
    file.write_text('bucket = "b"\nkey = "project52/brief-16/bootstrap/terraform.tfstate"\n', encoding="utf-8")
    assert tool.backend_problem(folder) is None
    file.write_text('key = "project51/brief-11/bootstrap/terraform.tfstate"\n', encoding="utf-8")
    assert tool.backend_problem(folder)


def test_code_that_runs_during_a_plan_is_refused(tmp_path):
    assert tool.module_problems(tool.BRIEF / "bootstrap") == []
    assert tool.module_problems(tmp_path) == [".terraform.lock.hcl is missing"]
    lock = tmp_path / ".terraform.lock.hcl"
    lock.write_text('provider "registry.terraform.io/hashicorp/aws" {\n}\n', encoding="utf-8")
    assert tool.module_problems(tmp_path) == []
    (tmp_path / "x.tf").write_text('data "external" "x" {}\nmodule "m" {\n  source = "git::https://example.com/x"\n}\n', encoding="utf-8")
    assert len(tool.module_problems(tmp_path)) == 2
    lock.write_text('provider "registry.terraform.io/hashicorp/null" {\n}\n', encoding="utf-8")
    assert len(tool.module_problems(tmp_path)) == 3
