"""Package check, staging of the sets and the list of leftovers. No AWS, no download."""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

BRIEF = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(BRIEF / "tools"))

import leftovers  # noqa: E402
import package_check  # noqa: E402
import stage_sets  # noqa: E402

SET = "b" * 16
CSV = b"id,y\nr1,1\n"


def stage(tmp_path: Path, kind: str) -> Path:
    folder = tmp_path / kind
    for target, source in package_check.OWN[kind].items():
        path = folder / target
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes((BRIEF / source).read_bytes())
    return folder


def add_set(folder: Path, name="frozen", csv=CSV, question="How many rows?") -> Path:
    root = folder / "sets" / name
    (root / "data" / SET).mkdir(parents=True)
    (root / "data" / SET / "cases.csv").write_bytes(csv)
    row = {"task_id": "a" * 16, "question": question, "censoring": None,
           "tables": [{"name": "cases", "path": f"data/{SET}/cases.csv"}]}
    (root / "tasks.ndjson").write_bytes((json.dumps(row) + "\n").encode())
    (root / "SHA256SUMS").write_text(
        f"{hashlib.sha256(csv).hexdigest()}  data/{SET}/cases.csv\n"
        f"{hashlib.sha256((root / 'tasks.ndjson').read_bytes()).hexdigest()}  tasks.ndjson\n"
        f"{'0' * 64}  labels.ndjson\n", encoding="utf-8")
    return root


@pytest.mark.parametrize("kind", ["sandbox", "analyst"])
def test_the_own_files_of_a_package_exist_and_pass(tmp_path, kind):
    assert package_check.check(kind, stage(tmp_path, kind)) > 0


@pytest.mark.parametrize("kind", ["sandbox", "analyst"])
def test_the_listed_files_are_enough_to_import_the_handler(tmp_path, kind):
    folder = stage(tmp_path, kind)
    code = (f"import sys; sys.path.insert(0, {str(folder)!r});"
            f"import b20_exec.lambda_{kind} as h, runner;"
            "assert h.__file__.startswith(sys.path[0]); assert runner.__file__.startswith(sys.path[0])")
    subprocess.run([sys.executable, "-P", "-B", "-c", code], check=True, cwd=tmp_path)


def test_a_set_with_its_sums_passes(tmp_path):
    folder = stage(tmp_path, "analyst")
    add_set(folder)
    assert package_check.check("analyst", folder) > 0


@pytest.mark.parametrize("path", [
    "sets/frozen/labels.ndjson", "sets/frozen/dgp.yaml", "sets/frozen/manifest.json",
    "sets/frozen/data/x/cases.csv", "b20_exec/local.py", "b20_grade/grade.py", "reference.py",
    "labels.holdout.ndjson", "contracts/other.json"])
def test_a_planted_file_fails_the_check(tmp_path, path):
    folder = stage(tmp_path, "analyst")
    add_set(folder)
    (folder / path).parent.mkdir(parents=True, exist_ok=True)
    (folder / path).write_text("x", encoding="utf-8")
    with pytest.raises(package_check.PackageError):
        package_check.check("analyst", folder)


def test_the_sandbox_holds_no_table(tmp_path):
    folder = stage(tmp_path, "sandbox")
    add_set(folder)
    with pytest.raises(package_check.PackageError):
        package_check.check("sandbox", folder)


@pytest.mark.parametrize("changes", [
    {"question": "Is this confounding?"},
    {"csv": b"id,survivorship\nr1,1\n"},
    {"csv": b"id\n" + b"x\n" * 1_250_001},
    {"name": "fresh", "csv": b"id\n" + b"1\n" * 2001},
])
def test_a_leak_or_an_oversize_set_fails(tmp_path, changes):
    folder = stage(tmp_path, "analyst")
    root = add_set(folder, **changes)
    if root.name == "fresh":
        (root / "tasks.ndjson").rename(root / "sets.ndjson")
        sums = (root / "SHA256SUMS").read_text(encoding="utf-8").replace("tasks.ndjson", "sets.ndjson")
        (root / "SHA256SUMS").write_text(sums, encoding="utf-8")
    with pytest.raises(package_check.PackageError, match="names a family|exceed|rows"):
        package_check.check("analyst", folder)


def test_a_changed_table_fails(tmp_path):
    folder = stage(tmp_path, "analyst")
    (add_set(folder) / "data" / SET / "cases.csv").write_bytes(b"id,y\nr1,2\n")
    with pytest.raises(package_check.PackageError, match="differs"):
        package_check.check("analyst", folder)


def test_the_zip_is_the_same_twice_and_has_a_fixed_order(tmp_path):
    folder = stage(tmp_path, "sandbox")
    first = package_check.zip_folder(folder, tmp_path / "1.zip")
    for path in folder.rglob("*.py"):
        path.touch()
    assert package_check.zip_folder(folder, tmp_path / "2.zip") == first
    with zipfile.ZipFile(tmp_path / "1.zip") as archive:
        assert archive.namelist() == sorted(package_check.OWN["sandbox"])


def test_copy_set_takes_no_labels(tmp_path):
    source = add_set(tmp_path / "committed")
    for name in ("labels.ndjson", "dgp.yaml", "manifest.json"):
        (source / name).write_text("secret", encoding="utf-8")
    assert stage_sets.copy_set(source, tmp_path / "out") == 1
    found = sorted(p.relative_to(tmp_path / "out").as_posix()
                   for p in (tmp_path / "out").rglob("*") if p.is_file())
    assert found == ["SHA256SUMS", f"data/{SET}/cases.csv", "tasks.ndjson"]


class Cli:
    """Answers by the operation; a string is an error of the CLI."""

    def __init__(self, **answers):
        self.answers = {"get-caller-identity": {"Account": "0" * 12}, **answers}
        self.called = []

    def __call__(self, command, **_):
        operation = command[2]
        self.called.append(operation)
        missing = {"get-function": "ResourceNotFoundException", "get-parameter": "ParameterNotFound"}
        answer = self.answers.get(operation, missing.get(operation, {}))
        failed = isinstance(answer, str)
        return subprocess.CompletedProcess(
            command, int(failed), "" if failed else json.dumps(answer),
            f"An error occurred ({answer}) for arn:aws:x::{'1' * 12}:y" if failed else "")


def run(capsys, **answers):
    cli = Cli(**{key.replace("_", "-"): value for key, value in answers.items()})
    code = leftovers.main(leftovers.Aws(run=cli, cli="aws"))
    assert all(name.startswith(("get-", "describe-", "list-")) for name in cli.called)
    out = capsys.readouterr()
    assert "1" * 12 not in out.out + out.err
    return code, out.out


def test_nothing_left(capsys):
    code, out = run(capsys)
    assert code == 0 and "network interfaces: none" in out


@pytest.mark.parametrize("interface", [{"Status": "available", "InterfaceType": "lambda"},
                                       {"Status": "in-use", "InterfaceType": "interface"}])
def test_an_orphaned_network_interface_is_named(capsys, interface):
    code, out = run(capsys, describe_network_interfaces={"NetworkInterfaces": [interface]})
    assert code == 3 and "1 ORPHANED" in out


def test_an_interface_that_lambda_still_releases(capsys):
    code, out = run(capsys, describe_network_interfaces={
        "NetworkInterfaces": [{"Status": "in-use", "InterfaceType": "lambda"}]})
    assert code == 3 and "still held by Lambda" in out and "ORPHANED" not in out


def test_no_interface_is_orphaned_while_the_function_exists_or_is_unknown(capsys):
    eni = {"NetworkInterfaces": [{"Status": "available", "InterfaceType": "lambda"}]}
    for function, expected in (({"Configuration": {}}, 3), ("AccessDeniedException", 2)):
        code, out = run(capsys, get_function=function, describe_network_interfaces=eni)
        assert code == expected and "ORPHANED" not in out


def test_a_check_that_cannot_run_is_not_reported_as_gone(capsys):
    code, out = run(capsys, describe_vpcs="UnauthorizedOperation")
    assert code == 2 and "VPC: not verified" in out


def test_what_is_kept_does_not_count_as_left(capsys):
    code, out = run(capsys, list_object_versions={"Versions": [{}, {}]})
    assert code == 0 and "exec/: 2 versions" in out


def test_fresh_tables_are_generated_and_compared_with_the_committed_sums(tmp_path):
    """Development seeds only: the frozen set waits for the owner."""
    from b20_grade.freeze import load_source
    from b20_grade.fresh import write_fresh
    from b20_grade.grade import RATE_FAMILIES
    from b20_grade.screen import SOURCE

    family = sorted(RATE_FAMILIES)[0]
    frozen, committed = tmp_path / "set", tmp_path / "committed"
    frozen.mkdir()
    task = {"task_id": "a" * 16, "family": family, "candidate": 0}
    (frozen / "dgp.yaml").write_text(json.dumps({"purpose": "dev", "tasks": [task]}), encoding="utf-8")
    source = load_source(SOURCE)
    write_fresh(source, [(task["task_id"], source.candidate(family, "dev", 0))], committed, "dev")
    assert stage_sets.build_fresh(frozen, committed, tmp_path / "out") == 1
    assert not (tmp_path / "out" / "labels.ndjson").exists()
    assert (tmp_path / "out" / "sets.ndjson").is_file()
    (committed / "SHA256SUMS").write_bytes(b"")
    with pytest.raises(stage_sets.StageError):
        stage_sets.build_fresh(frozen, committed, tmp_path / "out2")


def test_the_drill_set_is_staged_and_the_analyst_can_read_it(tmp_path):
    from b20_drills import execute
    from b20_exec.table_store import TableStore

    folder = stage(tmp_path, "analyst")
    assert stage_sets.build_drills(stage_sets.DRILLS, folder / "sets" / "drills") == 1
    assert package_check.check("analyst", folder) > 0
    question_id, table_set_id = execute.drill_set()
    loaded = TableStore(folder / "sets" / "drills").load(question_id, table_set_id)
    assert loaded["notes"].encode("ascii") == (execute.DATA / "notes.csv").read_bytes()
