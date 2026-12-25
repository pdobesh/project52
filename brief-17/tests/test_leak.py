"""Leak test (PLAN B17-07): nothing a system under test reads names the expected answer.

Surfaces: function payload, Nova Lite prompt and tool enum, S3 keys, file names, IDs and
the function zip. Each check is a function that returns findings; each surface has its own
positive control. A surface whose producer is not in the tree yet is skipped.

`task_id` is the allowed label-line field, and the value of `service` is allowed.
Set B17_PACKAGE_ZIP to check a built function zip as well.
"""

import ast
import json
import os
import re
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]

CLASSES = (
    "cpu_saturation",
    "memory_leak",
    "crash_loop",
    "error_burst",
    "latency_regression",
    "queue_lag",
)
LABEL_FIELDS = {"fault_class", "difficulty", "confuser_class", "ambiguous", "label_observed", "bayes_p"}
# Keys of dgp.yaml, the stub's included. The first set is distinctive enough to search text for.
DGP_DISTINCT = {"priors", "prototype", "ambiguous_rate", "label_noise", "group_noise_sd",
                "variant_noise_sd", "class_assignment"}
DGP_KEYS = DGP_DISTINCT | {"classes", "services", "mix"}
# Drill manifest and fault names.
FAULT_NAMES = ("drill_manifest", "drill_set", "drill_kind", "fault_type", "silent_worse", "shuffled")
FAULT_TOKENS = {"slow", "crash", "worse", "shuffled"}
KEY_PREFIXES = ("snapshots/", "models/", "inference-log/", "packages/", "releases/", "release-log/")
LEAKY_VARIABLES = LABEL_FIELDS | {"label", "kind", "fault", "fault_type", "drill_kind", "pred"}
# Packages that go into the function zip (release adds the model and its manifest).
ZIPPED = ("b17_serve", "b17_rules", "b17_data")


def _names(text, names):
    return sorted(n for n in names if re.search(rf"(?<![A-Za-z0-9]){re.escape(n)}(?![A-Za-z0-9])", text))


def _fault_words(name):
    tokens = set(re.split(r"[^a-z0-9]+", name.lower()))
    return sorted(tokens & FAULT_TOKENS) + _names(name.lower(), FAULT_NAMES + CLASSES)


def check_payload(value):
    """A request to the function: {"source", "tasks": [task lines]} or a part of it."""
    findings = []
    if isinstance(value, dict):
        for key, item in value.items():
            if key in LABEL_FIELDS | DGP_KEYS or key in FAULT_NAMES:
                findings.append(f"key {key}")
            if key != "service":
                findings += check_payload(item)
    elif isinstance(value, list):
        for item in value:
            findings += check_payload(item)
    elif isinstance(value, str) and (value in CLASSES or _names(value, FAULT_NAMES)):
        findings.append("class or fault name as a value")
    return findings


def check_prompt(text):
    """Prompt or tool definition: class names only as the complete list of options."""
    findings = [f"names {n}" for n in _names(text, LABEL_FIELDS - {"fault_class"} | DGP_DISTINCT | set(FAULT_NAMES))]
    # fault_class is also the name of the tool's answer field; a value beside it is a leak.
    if re.search(r'fault_class"?\s*[:=]\s*"?(%s)' % "|".join(CLASSES), text):
        findings.append("an expected fault_class")
    present = _names(text, CLASSES)
    if present and len(present) != len(CLASSES):
        findings.append("a partial list of classes")
    return findings


def check_enums(schema):
    findings = []
    if isinstance(schema, dict):
        enum = schema.get("enum")
        if isinstance(enum, list) and set(CLASSES) & set(enum) and not set(CLASSES) <= set(enum):
            findings.append("a partial class enum")
        for item in schema.values():
            findings += check_enums(item)
    elif isinstance(schema, list):
        for item in schema:
            findings += check_enums(item)
    return findings


def check_key_templates(source):
    """S3 key literals and f-strings in Python source."""
    findings = []
    tree = ast.parse(source)
    inner = {id(part) for node in ast.walk(tree) if isinstance(node, ast.JoinedStr) for part in node.values}
    for node in ast.walk(tree):
        literal, variables = "", []
        if isinstance(node, ast.JoinedStr):
            for part in node.values:
                if isinstance(part, ast.Constant):
                    literal += str(part.value)
                else:
                    literal += "X"
                    for leaf in ast.walk(part.value):
                        if isinstance(leaf, ast.Name):
                            variables.append(leaf.id)
                        elif isinstance(leaf, ast.Attribute):
                            variables.append(leaf.attr)
                        elif isinstance(leaf, ast.Constant):
                            variables.append(str(leaf.value))
        elif isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in inner:
            literal = node.value
        if literal.startswith(KEY_PREFIXES):
            findings += [f"line {node.lineno}: variable {v}" for v in variables if v in LEAKY_VARIABLES]
            findings += [f"line {node.lineno}: {w}" for w in _fault_words(literal)]
    return findings


def check_file_name(name):
    return _fault_words(name)


def check_ids(value):
    """Every *_id of a record is opaque: no class or fault name in it."""
    return [
        f"{key} names {word}"
        for key, item in value.items()
        if key.endswith("_id") and key != "model_id" and isinstance(item, str)
        for word in _fault_words(item)
    ]


def check_zip(entries):
    """entries: (name, bytes) pairs of the files in the function zip."""
    findings = []
    for name, data in entries:
        base = name.rsplit("/", 1)[-1].lower()
        if base.startswith(("labels", "oof", "dgp")) or _fault_words(base):
            findings.append(f"{name}: file must not be in the zip")
        # Third-party code in the zip uses words like "ambiguous"; only our files are read.
        ours = name.startswith(ZIPPED) or name in ("model.onnx", "manifest.json")
        if ours and name != "manifest.json":
            text = data.decode("latin-1")
            findings += [f"{name}: {n}" for n in _names(text, LABEL_FIELDS - {"fault_class", "ambiguous"})]
    return findings


def _files(*patterns):
    found = {p for pattern in patterns for p in ROOT.glob(pattern) if p.is_file()}
    return sorted(p for p in found if "__pycache__" not in p.parts)


def _records(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def _require(files, what):
    if not files:
        pytest.skip(f"no {what} yet")
    return files


# --- payload ---------------------------------------------------------------

def test_payload_control():
    task = {"task_id": "50b94e51fabf4f25", "service": "api", "x_01": 0.2, "split": "test"}
    assert check_payload({"source": "replay", "tasks": [task]}) == []
    for leak in ({"label_observed": "crash_loop"}, {"bayes_p": 0.9}, {"priors": []}, {"note": "queue_lag"}):
        assert check_payload({"source": "replay", "tasks": [{**task, **leak}]}), leak


def test_payload_task_lines():
    # Snapshot train and test lines carry label_observed; a request is built from task lines.
    for path in _require(_files("tests/fixtures/**/tasks*.ndjson", "handover/tasks*.ndjson"), "task lines"):
        assert check_payload(_records(path)) == [], path.name


# --- prompt ----------------------------------------------------------------

def test_prompt_control():
    listed = ", ".join(CLASSES)
    assert check_prompt(f"Answer fault_class, one of: {listed}.") == []
    assert check_prompt(f"Options: {listed}. fault_class: crash_loop")
    assert check_prompt("This looks like crash_loop.")
    assert check_prompt(f"{listed}. difficulty 0.4")
    assert check_enums({"input": {"enum": list(CLASSES)}}) == []
    assert check_enums({"input": {"enum": ["crash_loop"]}})


def test_prompt_files():
    for path in _require(_files("evals/**/*prompt*", "evals/**/*tool*"), "prompt"):
        if path.suffix == ".py" or path.name == "prompt-lock.json":
            continue
        text = path.read_text(encoding="utf-8")
        assert check_prompt(text) == [], path.name
        if path.suffix == ".json":
            assert check_enums(json.loads(text)) == [], path.name


# --- S3 keys ---------------------------------------------------------------

def test_key_control():
    assert check_key_templates('k = f"snapshots/{snapshot_id}/manifest.json"') == []
    assert check_key_templates('k = f"inference-log/dt={day}/{invocation_id}.ndjson"') == []
    assert check_key_templates('k = f"release-log/{run_id}/{kind}.json"')
    assert check_key_templates('k = f"models/{row[\'fault_class\']}/model.onnx"')
    assert check_key_templates('k = "packages/slow/a.zip"')


def test_key_templates_in_source():
    for path in _require(_files("b17_*/**/*.py", "tools/*.py", "evals/**/*.py"), "source"):
        assert check_key_templates(path.read_text(encoding="utf-8")) == [], path.name


# --- file names and IDs ----------------------------------------------------

def test_file_name_control():
    assert check_file_name("tests/fixtures/triage-stub/tasks.ndjson") == []
    assert check_file_name("releases/crash_loop.json")
    assert check_file_name("run-slow-1.json")


def test_file_names():
    # Data files only: source and documents are not read by a system under test.
    data = _files(*(f"**/*.{s}" for s in ("json", "ndjson", "csv", "onnx", "yaml", "yml", "txt", "zip")))
    for path in _require(data, "data files"):
        rel = path.relative_to(ROOT).as_posix()
        assert check_file_name(rel) == [], rel


def test_id_control():
    good = {"task_id": "50b94e51fabf4f25", "drill_run_id": "dr-20270112T101500Z-1a2b3c4d"}
    assert check_ids(good) == []
    assert check_ids({"drill_run_id": "dr-slow-1"})
    assert check_ids({"task_id": "queue_lag-0001"})


def test_ids_in_task_lines():
    for path in _require(_files("tests/fixtures/**/tasks*.ndjson", "handover/*.ndjson"), "records"):
        for record in _records(path):
            assert check_ids(record) == [], path.name


# --- zip -------------------------------------------------------------------

def test_zip_control():
    assert check_zip([("b17_serve/handler.py", b"x = 1"), ("model.onnx", b"\x08")]) == []
    for bad in ("dgp.yaml", "oof-0a.ndjson", "data/labels.ndjson"):
        assert check_zip([(bad, b"")]), bad
    assert check_zip([("b17_serve/handler.py", b"row['label_observed']")])


def test_zip_sources():
    from b17_release.package import CODE

    files = _require(_files(*CODE["model"]), "serve package")
    assert len(files) == len(CODE["model"])
    assert check_zip((p.relative_to(ROOT).as_posix(), p.read_bytes()) for p in files) == []


def test_built_zip():
    built = os.environ.get("B17_PACKAGE_ZIP")
    if not built:
        pytest.skip("B17_PACKAGE_ZIP is not set")
    with zipfile.ZipFile(built) as archive:
        assert check_zip((n, archive.read(n)) for n in archive.namelist()) == []
