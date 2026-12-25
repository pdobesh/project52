import hashlib
import json
import os
from pathlib import Path

import pytest

from b20_exec import allowlist, local, manifest

if os.name != "posix":
    pytest.skip("the runner needs Linux", allow_module_level=True)
pytest.importorskip("jsonschema")

PROGRAMS = Path(__file__).parent / "programs"
MEAN = (PROGRAMS / "mean.py").read_text(encoding="utf-8")
TABLES = {"t": "id,v\n1,1\n2,2\n3,3\n"}


@pytest.fixture
def listing(tmp_path):
    path = tmp_path / "allow.sha256"
    path.write_text("".join(
        f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.relative_to(local.ROOT).as_posix()}\n"
        for p in sorted(PROGRAMS.glob("*.py"))), encoding="utf-8")
    return path


def go(listing, scratch, code=MEAN, **changes):
    arguments = dict(code=code, tables=TABLES, contract={"tables": ["t"]}, seeds=[1],
                     question_id="a" * 16, table_set_id="b" * 16,
                     run_id="b20-20261225T000000Z-0123abcd", listing=listing, scratch=scratch)
    arguments.update(changes)
    return local.run_local(**arguments)


def test_manifest_and_files(listing, tmp_path):
    got = go(listing, tmp_path)
    assert got["exit_status"] == "ok", got["stdout"]
    assert got["result_vars"] == {"answer": 2, "n_used": 3}
    folder = tmp_path / "exec" / got["exec_id"]
    record = json.loads((folder / "manifest.json").read_bytes())
    assert record == got["manifest"] == manifest.validate(record)
    assert got["manifest_sha256"] == hashlib.sha256((folder / "manifest.json").read_bytes()).hexdigest()
    assert record["backend"] == "local" and record["model_id"] is None
    assert record["inputs"][0]["source_sha256"] == record["inputs"][0]["sha256"]
    assert [o["name"] for o in record["outputs"]] == ["result_vars", "run_log"]
    assert (folder / "code.py").read_text(encoding="utf-8") == MEAN


def test_table_entries_and_paths(listing, tmp_path):
    path = tmp_path / "t.csv"
    path.write_bytes(TABLES["t"].encode())
    for tables in ({"t": path}, {"t": TABLES["t"].encode()}, [{"name": "t", "path": str(path)}]):
        assert go(listing, tmp_path, tables=tables)["result_vars"]["answer"] == 2


@pytest.mark.parametrize("changes, code", [
    ({"code": MEAN + " "}, "not_listed"),
    ({"model_id": "amazon.nova-lite-v1:0"}, "model_program"),
    ({"relation": "dup_rows"}, "relation_failed"),
])
def test_refusals_write_nothing(listing, tmp_path, changes, code):
    with pytest.raises(local.LocalRefused) as refused:
        go(listing, tmp_path, **changes)
    assert refused.value.code == code and not (tmp_path / "exec").exists()


def test_replay(listing, tmp_path):
    from b20_exec import canon

    first = go(listing, tmp_path)
    wanted = canon.result_vars_sha256(first["result_vars"])
    same = go(listing, tmp_path, relation="replay", replay_result_sha256=wanted)
    other = go(listing, tmp_path, relation="replay", replay_result_sha256="0" * 64)
    assert (first["replay_ok"], same["replay_ok"], other["replay_ok"]) == (None, True, False)
    assert same["manifest"]["replay_ok"] is True


def test_access_keys_leave_no_trace(listing, tmp_path):
    got = go(listing, tmp_path, code=(PROGRAMS / "print_key.py").read_text(encoding="utf-8"))
    assert got["result_vars"]["note"] == "<REDACTED>" and got["stdout"] == "<REDACTED>\n"
    stored = b"".join(p.read_bytes() for p in (tmp_path / "exec").rglob("*.json"))
    assert ("AK" + "IA" + "0" * 16).encode() not in stored


def test_refused_by_the_runner_still_has_a_manifest(listing, tmp_path):
    got = go(listing, tmp_path, limits={"wall_s": 31})
    assert got["exit_status"] == "refused" and got["refusal_code"] == "bad_limits"
    assert got["manifest"]["exit_status"] == "refused"


def _record(listing, tmp_path):
    return go(listing, tmp_path)["manifest"]


@pytest.mark.parametrize("change", [
    {"model_id": "amazon.nova-lite-v1:0", "prompt_sha256": "0" * 64},
    {"result_vars": None}, {"extra": 1}, {"backend": "lambda"}, {"replay_ok": True}, {"inputs": []},
])
def test_manifest_rules(listing, tmp_path, change):
    with pytest.raises(manifest.ManifestError):
        manifest.validate({**_record(listing, tmp_path), **change})


def test_manifest_of_a_model_on_lambda(listing, tmp_path):
    manifest.validate({**_record(listing, tmp_path), "backend": "lambda", "package_sha256": "0" * 64,
                       "model_id": "amazon.nova-lite-v1:0", "prompt_sha256": "1" * 64})


def test_allowlist_changes_with_one_byte(tmp_path):
    program = tmp_path / "tests" / "exec" / "programs" / "p.py"
    program.parent.mkdir(parents=True)
    program.write_bytes(b"x = 1\n")
    listing = tmp_path / "list"
    listing.write_text(allowlist.render(tmp_path), encoding="utf-8")
    assert allowlist.allows("x = 1\n", listing=listing, root=tmp_path)
    assert not allowlist.allows("x = 2\n", listing=listing, root=tmp_path)
    program.write_bytes(b"x = 2\n")
    assert not allowlist.allows("x = 1\n", listing=listing, root=tmp_path)
