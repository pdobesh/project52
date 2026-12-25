"""Leak test: the decision function gets no label, and no holdout label is in Git, logs or artifacts.

Every search that must find nothing has a planted case that it must find.

    python tests/test_leak.py <path> ...     scans downloaded logs and artifacts; exit 1 on a finding
"""
import _strptime  # noqa: F401  the first strptime would open its .pyc inside the file check (L2)
import ast
import hashlib
import json
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
REPO = ROOT.parent
for entry in (ROOT, ROOT / "tests"):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))

from b18_decide import handler  # noqa: E402
from test_decide import Aws, event, make  # noqa: E402

CLASSES = ("cpu_saturation", "memory_leak", "crash_loop", "error_burst", "latency_regression", "queue_lag")
LABEL_FIELDS = {"label_observed", "fault_class", "ambiguous", "confuser_class", "difficulty", "bayes_p"}
# With the public predictions, a result per holdout task gives its label away too.
SEALED_FIELDS = LABEL_FIELDS | {"outcome", "is_correct", "wrong", "correct"}
FORBIDDEN_FILES = ("labels", "dgp.yaml", "holdout", "injection")
FORBIDDEN_MODULES = ("b18_certify.errors", "b18_decide.demo", "b18_audit", "b18_certify.run")
TRIAGE = REPO / "brief-16/fixtures/labsim/v1/triage-v1"
_HEX16 = re.compile(r"(?<![0-9a-f])[0-9a-f]{16}(?![0-9a-f])")


# --- what the source of the function names (L1) -----------------------------------------------------

def _module_file(name, root):
    base = root.joinpath(*name.split("."))
    return next((p for p in (base.with_suffix(".py"), base / "__init__.py") if p.is_file()), None)


def _imports(tree, module):
    package = module.rsplit(".", 1)[0]
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            yield from (a.name for a in node.names)
        elif isinstance(node, ast.ImportFrom):
            base = f"{package}.{node.module or ''}".rstrip(".") if node.level else node.module
            yield base
            yield from (f"{base}.{a.name}" for a in node.names)


def source_findings(start, root=ROOT) -> list[str]:
    """Follows the imports of a module inside the brief and lists label names and forbidden modules."""
    found, queue, seen = [], [start], set()
    while queue:
        name = queue.pop()
        if name in seen:
            continue
        seen.add(name)
        if name.startswith(FORBIDDEN_MODULES):
            found.append(f"imports {name}")
        path = _module_file(name, root)
        if path is None:
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"))
        queue += _imports(tree, name)
        # score.py lists the label fields to refuse them; that guard is not a use.
        guard = {
            id(leaf) for node in ast.walk(tree)
            if isinstance(node, ast.Assign) and any(getattr(t, "id", "") == "_LABEL_FIELDS" for t in node.targets)
            for leaf in ast.walk(node)
        }
        docs = {
            id(node.body[0].value) for node in ast.walk(tree)
            if isinstance(node, (ast.Module, ast.FunctionDef, ast.ClassDef)) and node.body
            and isinstance(node.body[0], ast.Expr)
        }
        for node in ast.walk(tree):
            if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in guard | docs:
                if node.value in LABEL_FIELDS or any(w in node.value.lower() for w in FORBIDDEN_FILES):
                    found.append(f"{name}: {node.value!r}")
    return found


def test_the_source_names_no_label():
    assert source_findings("b18_decide.handler") == []


@pytest.mark.parametrize("code", [
    "def f(row):\n    return row['label_observed']\n",
    "PATH = 'fixtures/stub/labels.ndjson'\n",
    "from b18_certify import errors\n",
    "from .demo import main\n",
])
def test_the_source_check_finds_a_planted_label(tmp_path, code):
    package = tmp_path / "b18_decide"
    package.mkdir()
    (package / "handler.py").write_text("from . import extra\n", encoding="utf-8")
    (package / "extra.py").write_text(code, encoding="utf-8")
    assert source_findings("b18_decide.handler", tmp_path)


# --- which files are opened at run time (L2) -----------------------------------------------------------

_opened = None


def _hook(name, args):
    if name == "open" and _opened is not None and isinstance(args[0], (str, bytes)):
        _opened.append(str(args[0]))


sys.addaudithook(_hook)


def files_opened(action) -> set[str]:
    global _opened
    _opened = []
    try:
        action()
        return {Path(p).name for p in _opened}
    finally:
        _opened = None


def test_the_function_opens_only_its_policy():
    assert files_opened(lambda: make(Aws(), handler.load_policy()).handle(event())) == {"policy-v1.json"}


def test_the_file_check_finds_a_planted_read(tmp_path):
    planted = tmp_path / "labels.ndjson"
    planted.write_text("{}\n", encoding="utf-8")
    assert files_opened(planted.read_text) == {"labels.ndjson"}


# --- what may come in (L3) ----------------------------------------------------------------------------

@pytest.mark.parametrize("field", sorted(LABEL_FIELDS))
@pytest.mark.parametrize("place", ["event", "item", "task", "prediction"])
def test_a_label_in_the_event_is_refused(field, place):
    aws, bad = Aws(), event()
    target = {
        "event": bad, "item": bad["items"][0], "task": bad["items"][0]["task"],
        "prediction": bad["items"][0]["predictions"][0],
    }[place]
    target[field] = "queue_lag"
    with pytest.raises(handler.InputInvalid) as error:
        make(aws).handle(bad)
    assert field not in str(error.value) and "queue_lag" not in str(error.value)
    assert not aws.objects and not aws.items


# --- names, records and logs (L4, L5, L6) ---------------------------------------------------------------

ANSWERS = {"answer", "pred", "model_pred", "rules_pred"}  # answers of a system, not labels


def name_findings(value, path="") -> list[str]:
    """Class names in keys and in every text except the answers; label fields in keys."""
    if isinstance(value, dict):
        found = [f"{path}.{k}" for k in value if k in LABEL_FIELDS or any(c in k for c in CLASSES)]
        return found + [f for k, v in value.items() if k not in ANSWERS for f in name_findings(v, f"{path}.{k}")]
    if isinstance(value, list):
        return [f for i, v in enumerate(value) for f in name_findings(v, f"{path}[{i}]")]
    return [path] if isinstance(value, str) and any(c in value for c in CLASSES) else []


def _run(batch):
    aws, lines = Aws(), []
    answer = make(aws, log=lines.append).handle(batch)
    return aws, answer, lines


def _mixed():
    batch = event(4)
    batch["items"][2]["predictions"][0]["p_max"] = 0.1
    return batch


def test_nothing_the_function_reads_or_writes_names_a_class():
    batch = _mixed()
    aws, answer, lines = _run(batch)
    seen = [batch, answer, aws.records(), list(aws.objects), list(aws.items.values()), lines]
    assert name_findings(seen) == []


@pytest.mark.parametrize("planted", [
    {"decisions/error_burst/1.ndjson": 1}, [{"summary": "looks like queue_lag"}],
    {"label_observed": 1}, ["streams/memory_leak"],
])
def test_the_name_check_finds_a_planted_class(planted):
    assert name_findings(planted)


def test_the_task_lines_do_not_name_a_class():
    checked = 0
    for path in (ROOT / "fixtures/stub/tasks.ndjson", TRIAGE / "tasks.ndjson"):
        if path.is_file():
            with path.open(encoding="utf-8") as lines:
                for line in lines:
                    checked += 1
                    assert name_findings(json.loads(line)) == [], path.name
    if not checked:
        pytest.skip("no task lines yet")


def test_the_log_holds_no_input():
    batch = _mixed()
    _, _, lines = _run(batch)
    text = "\n".join(lines)
    assert set(json.loads(lines[0])) == {"run_id", "batch_no", "repeated", "reasons"} and len(lines) == 1
    assert not any(i["task"]["task_id"] in text or i["task"]["summary"] in text for i in batch["items"])


def test_stream_position_does_not_change_a_decision():
    late = _mixed()
    for item in late["items"]:
        item["seq_no"] += 500
    assert _run(late)[1]["decisions"] == _run(_mixed())[1]["decisions"]


# --- the sealed labels in files (L7) ----------------------------------------------------------------------

def _dicts(value):
    if isinstance(value, dict):
        yield value
        value = list(value.values())
    if isinstance(value, list):
        for part in value:
            yield from _dicts(part)


def _object_leaks(obj, ids) -> bool:
    for part in _dicts(obj):
        if SEALED_FIELDS & part.keys() and any(isinstance(v, str) and v in ids for v in part.values()):
            return True
        if any(k in ids and isinstance(v, (str, bool)) for k, v in part.items()):
            return True  # {"<task_id>": "<class>"}
    return False


def file_findings(paths, ids, labels_sha256=None) -> list[str]:
    """Files that hold a holdout label: by name, by hash or by a line that joins an ID with a result."""
    found, ids = [], frozenset(ids)
    paths = [Path(p) for p in paths]
    with ThreadPoolExecutor(16) as pool:  # the reads wait for the disk; the order of the findings stays
        contents = list(pool.map(lambda p: None if p.name == "labels.holdout.ndjson" else p.read_bytes(), paths))
    for path, data in zip(paths, contents):
        if data is None:
            found.append(f"{path.name}: file name")
            continue
        if labels_sha256 and hashlib.sha256(data).hexdigest() == labels_sha256:
            found.append(f"{path.name}: hash")
            continue
        text = data.decode("utf-8", errors="ignore")
        if not any(f in text for f in SEALED_FIELDS | set(CLASSES)):
            continue
        if ids.isdisjoint(_HEX16.findall(text)):
            continue
        if path.suffix == ".json":
            try:
                if _object_leaks(json.loads(text), ids):
                    found.append(f"{path.name}: object")
                continue
            except ValueError:
                pass
        for number, line in enumerate(text.splitlines(), 1):
            if ids.isdisjoint(_HEX16.findall(line)):
                continue
            try:
                leaks = _object_leaks(json.loads(line), ids)
            except ValueError:  # a log line or a table
                leaks = any(re.search(rf"\b{f}\b", line) for f in SEALED_FIELDS | set(CLASSES))
            if leaks:
                found.append(f"{path.name}:{number}")
    return found


def holdout_ids(folder=TRIAGE) -> set[str]:
    path = folder / "tasks.holdout.ndjson"
    if not path.is_file():
        return set()
    with path.open(encoding="utf-8") as lines:
        return {json.loads(line)["task_id"] for line in lines}


def holdout_hash(folder=TRIAGE):
    path = folder / "manifest.json"
    return json.loads(path.read_text(encoding="utf-8")).get("holdout_labels_sha256") if path.is_file() else None


def repository_files() -> list[Path]:
    """Every file Git tracks, and every new file that it does not ignore."""
    listed = subprocess.run(
        ["git", "-C", str(REPO), "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
        check=True, capture_output=True, timeout=300,
    ).stdout.decode("utf-8")
    return [p for p in (REPO / name for name in listed.split("\0") if name) if p.is_file()]


def test_no_holdout_label_is_in_the_repository():
    paths = repository_files()
    assert len(paths) > 10  # the list itself works
    ids, sealed = holdout_ids(), holdout_hash()
    assert file_findings(paths, ids, sealed) == []
    if not ids or not sealed:
        pytest.skip("file names only: tasks.holdout.ndjson and holdout_labels_sha256 are not here yet")


SECRET_ID = "50b94e51fabf4f25"
PLANTED = {
    "labels.holdout.ndjson": "{}\n",
    "renamed.bin": "sealed bytes\n",
    "labels.ndjson": json.dumps({"task_id": SECRET_ID, "fault_class": "queue_lag"}) + "\n",
    "results.ndjson": json.dumps({"task_id": SECRET_ID, "outcome": "wrong"}) + "\n",
    "nested.json": json.dumps({"rows": [{"id": SECRET_ID, "is_correct": True}]}, indent=1),
    "map.json": json.dumps({SECRET_ID: "queue_lag"}, indent=1),
    "job.log": f"2027-02-01 scoring {SECRET_ID} queue_lag\n",
}
HARMLESS = {
    "predictions.ndjson": json.dumps({"task_id": SECRET_ID, "pred": "queue_lag", "arm": "model"}) + "\n",
    "other.ndjson": json.dumps({"task_id": "f" * 16, "fault_class": "queue_lag"}) + "\n",
    "score.json": json.dumps({"errors_k": 3, "automated_m": 40, "schema": "holdout-score/v1"}),
}


@pytest.mark.parametrize("name", PLANTED)
def test_the_file_scan_finds_every_planted_label(tmp_path, name):
    path = tmp_path / name
    path.write_bytes(PLANTED[name].encode())
    sealed = hashlib.sha256(PLANTED["renamed.bin"].encode()).hexdigest()
    assert len(file_findings([path], {SECRET_ID}, sealed)) == 1


@pytest.mark.parametrize("name", HARMLESS)
def test_the_file_scan_accepts_public_files(tmp_path, name):
    path = tmp_path / name
    path.write_bytes(HARMLESS[name].encode())
    assert file_findings([path], {SECRET_ID}, "0" * 64) == []


def main(argv) -> int:
    ids, sealed = holdout_ids(), holdout_hash()
    if not argv or not ids or not sealed:
        print("needs paths to scan, tasks.holdout.ndjson and holdout_labels_sha256", file=sys.stderr)
        return 2
    paths = [f for a in map(Path, argv) for f in (sorted(a.rglob("*")) if a.is_dir() else [a]) if f.is_file()]
    found = file_findings(paths, ids, sealed)
    print("\n".join(found) or f"no holdout label in {len(paths)} files")
    return 1 if found or not paths else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
