"""The code hashes of the analysis plan cover what the main measurement runs."""

import functools
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))

import plan_hash


@functools.lru_cache(maxsize=None)
def covered(root=ROOT) -> set[Path]:
    out = set()
    for files in plan_hash.code_files(root).values():
        out.update([files] if isinstance(files, Path) else files)
    return {p.resolve() for p in out}


def test_the_code_block_of_the_plan_is_that_of_the_files():
    """Fails after a change of a hashed file: before the tag run `python tools/plan_hash.py fill`."""
    assert plan_hash.load_plan()["code"] == plan_hash.code_hashes()


@pytest.mark.parametrize("name", [
    "tools/run_verifier.py", "b20_exec/contract.py", "b20_exec/relations.py", "b20_traps/mutate.py",
    "traps/simpson_reversal/reference.py", "traps/simpson_reversal/naive.py",
    "traps/simpson_reversal/contract.json", "traps/simpson_reversal/contract_naive.json"])
def test_a_script_of_the_measurement_is_bound(name):
    assert (ROOT / name).resolve() in covered()


def test_every_module_the_measurement_loads_is_bound():
    script = """
import sys
from pathlib import Path
root = Path.cwd()
sys.path[:0] = [str(root), str(root / "tools")]
import run_verifier, b20_exec.local, b20_traps.mutate, b20_grade.backend, b20_grade.grade, b20_verify
import b20_verify.lock, b20_verify.profile, b20_exec.relations
b20_exec.local.load_runner()
for module in list(sys.modules.values()):
    path = getattr(module, "__file__", None)
    if path and root in Path(path).resolve().parents:
        print(Path(path).resolve().relative_to(root).as_posix())
"""
    loaded = subprocess.run([sys.executable, "-c", script], cwd=ROOT, capture_output=True, check=True,
                            text=True, timeout=300).stdout.split()
    assert loaded
    bound = covered()
    assert [n for n in loaded if (ROOT / n).resolve() not in bound] == []


def test_fill_writes_only_the_code_block(tmp_path):
    before = plan_hash.PLAN_PATH.read_text(encoding="utf-8")
    stale = before.replace(plan_hash.load_plan()["code"]["grader_tree_sha256"], "0" * 64)
    path = tmp_path / "plan.yaml"
    path.write_bytes(stale.encode("utf-8"))
    plan_hash.fill(path)
    after = path.read_bytes().decode("utf-8")
    assert plan_hash.parse_plan(after)["code"] == plan_hash.code_hashes()
    head, tail = before.split("code:\n")[0], before.split("\nagent:")[1]
    assert after.startswith(head) and after.endswith(tail) and "\r" not in after
