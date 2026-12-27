import hashlib
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from b19_monitor import canonical, monitor
from b19_score import build_reference, train_standin
from b19_stream import core, generate, layout

ROOT = Path(__file__).resolve().parents[1]
GOLDEN = Path(__file__).parent / "golden" / "demo-output.txt"
STREAM = layout.stream_id("stream-stub-v1", 0)

# Runs the demo with an audit hook that records, in order, every file opened under the copy.
RUNNER = """
import json, os, sys
root, log = sys.argv[1], sys.argv[2]
sys.path.insert(0, root)
opened = []
def hook(event, args):
    if event == "open" and isinstance(args[0], str):
        path = os.path.realpath(args[0])
        if path.startswith(os.path.realpath(root) + os.sep) and not path.endswith((".py", ".pyc")):
            opened.append(os.path.relpath(path, os.path.realpath(root)).replace(os.sep, "/"))
sys.addaudithook(hook)
from b19_monitor import demo
code = demo.main(root)
foreign = sorted(m for m in sys.modules if m.startswith(("b19_stream", "b19_score")))
with open(log, "w") as out:
    json.dump({"opened": opened, "foreign": foreign}, out)
sys.exit(code)
"""


@pytest.fixture(scope="module")
def inputs(tmp_path_factory):
    """Model, summary and default limits made from the stub reference; not the final thresholds."""
    folder = tmp_path_factory.mktemp("plan")
    tasks, labels = generate.generate_reference("stream-stub-v1")
    model_sha = train_standin.save(train_standin.train(tasks, labels), folder / "standin-model-v1.json")
    model = dict(json.loads((folder / "standin-model-v1.json").read_bytes()), sha256=model_sha)
    summary = canonical.dumps_line(build_reference.build(tasks, labels, model))
    (folder / "reference-summary-v1.json").write_bytes(summary)
    limits = {k: v for k, v in monitor.DEFAULT_THRESHOLDS.items() if k != "sha256"}
    limits.update(model_sha256=model_sha, reference_summary_sha256=canonical.sha256_hex(summary))
    (folder / "thresholds-v1.json").write_bytes(canonical.dumps_line(limits))
    return folder


@pytest.fixture(scope="module")
def template(tmp_path_factory, inputs):
    """The files of a copy, read from the working tree once (slow on a Windows mount)."""
    root = tmp_path_factory.mktemp("template")
    shutil.copytree(ROOT / "b19_monitor", root / "b19_monitor", ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copytree(ROOT / "fixtures" / "stub", root / "fixtures" / "stub")
    shutil.copytree(inputs, root / "plan")
    return root


@pytest.fixture
def copy(tmp_path, template):
    """A fresh copy for each test, which the test may change."""
    return Path(shutil.copytree(template, tmp_path / "copy"))


def run(root):
    log = root.parent / "audit.json"
    done = subprocess.run([sys.executable, "-I", "-B", "-c", RUNNER, str(root), str(log)],
                          capture_output=True, text=True, timeout=60)
    return done, json.loads(log.read_text())


def test_output_is_repeatable_and_reads_only_the_allowed_files(copy):
    first, audit = run(copy)
    second, _ = run(copy)
    assert first.returncode == 0, first.stderr
    assert first.stdout == second.stdout
    lines = first.stdout.splitlines()
    assert lines[-1] == "One stub stream. Not a rate."
    assert any(line.startswith("injection: covariate_shift, onset batch 5") for line in lines)
    stub = "fixtures/stub/"
    assert audit["opened"] == [
        stub + "manifest.json", stub + "SHA256SUMS",
        "plan/standin-model-v1.json", "plan/reference-summary-v1.json", "plan/thresholds-v1.json",
        stub + f"data/{STREAM}.tasks.ndjson", stub + f"data/{STREAM}.labels.ndjson",
        stub + "injections.ndjson",
    ]
    assert audit["foreign"] == []


def test_injection_is_opened_after_the_last_batch(copy, monkeypatch, capsys):
    from b19_monitor import demo

    events = []
    real_process, real_rows = monitor.process_batch, demo._rows
    monkeypatch.setattr(monitor, "process_batch",
                        lambda batch_no, *a: events.append(batch_no) or real_process(batch_no, *a))
    monkeypatch.setattr(demo, "_rows", lambda stub, listed, name: events.append(name) or real_rows(stub, listed, name))
    assert demo.main(copy) == 0
    assert events.index("injections.ndjson") > events.index(11)
    assert events[-1] == "injections.ndjson"


def restamp(stub, name, data):
    """Change a stub file and make the hashes agree again."""
    (stub / name).write_bytes(data)
    manifest = json.loads((stub / "manifest.json").read_bytes())
    for entry in manifest["files"]:
        if entry["path"] == name:
            entry["sha256"] = hashlib.sha256(data).hexdigest()
    sums = core.sums_bytes(manifest["files"])
    (stub / "SHA256SUMS").write_bytes(sums)
    manifest["taskset_sha256"] = hashlib.sha256(sums).hexdigest()
    (stub / "manifest.json").write_bytes(core.manifest_bytes(manifest))


def fails(copy):
    done, audit = run(copy)
    assert done.returncode == 1 and done.stdout == ""
    return done.stderr, audit


@pytest.mark.parametrize("name", [f"data/{STREAM}.tasks.ndjson", "injections.ndjson"])
def test_changed_byte_fails(copy, name):
    path = copy / "fixtures" / "stub" / name
    path.write_bytes(path.read_bytes().replace(b"1", b"2", 1))
    assert "hash mismatch" in fails(copy)[0]


def test_other_task_set_fails_before_any_row_is_read(copy):
    path = copy / "fixtures" / "stub" / "manifest.json"
    path.write_bytes(path.read_bytes().replace(b"stream-stub-v1", b"stream-v1"))
    _, audit = fails(copy)
    assert not any("data/" in name for name in audit["opened"])


def test_drift_row_fails(copy):
    stub = copy / "fixtures" / "stub"
    name = f"data/{STREAM}.tasks.ndjson"
    restamp(stub, name, (stub / name).read_bytes().replace(b'"split":"demo"', b'"split":"drift"', 1))
    assert "split drift" in fails(copy)[0]


def test_missing_file_fails(copy):
    (copy / "plan" / "thresholds-v1.json").unlink()
    fails(copy)


def test_thresholds_of_another_reference_fail(copy):
    path = copy / "plan" / "thresholds-v1.json"
    data = json.loads(path.read_bytes())
    data["reference_summary_sha256"] = "0" * 64
    path.write_bytes(canonical.dumps_line(data))
    assert "hash mismatch" in fails(copy)[0]


def test_stub_ids_do_not_meet_stream_v1():
    stub = {core.task_id("stream-stub-v1", n) for n in range(6800)}
    full = {core.task_id("stream-v1", n) for n in range(116000)}
    assert not stub & full


@pytest.mark.skipif(not (GOLDEN.is_file() and (ROOT / "plan" / "thresholds-v1.json").is_file()),
                    reason="the final thresholds and the golden output do not exist yet")
def test_golden_output(capsysbinary):
    from b19_monitor import demo

    assert demo.main() == 0
    assert capsysbinary.readouterr().out == GOLDEN.read_bytes()
