"""Leak test L1 to L10 (docs/plan/steps-16-17-ci.md): nothing the monitor reads names the answer.

Every case runs the real code and also a planted fault that the same check has to reject, with the case
number in the message. A module that does not exist yet is a skip with its path (pytest prints it); a
module that exists and does not import is an error.

The model and the reference summary are built here from the stub reference: the leak rules do not depend
on their values, and no committed file in plan/ is needed.
"""

import ast
import copy
import datetime
import importlib
import json
import multiprocessing
import os
import re
import sys
import zipfile
from concurrent.futures import ProcessPoolExecutor
from functools import lru_cache
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SCHEMA = ROOT.parent / "brief-16" / "contracts" / "inference-log-v1.schema.json"
DRIFT_TYPES = ("covariate_shift", "gradual_ramp", "broken_feature", "class_mix", "concept_swap",
               "unseen_class")
SPLIT_NAMES = ("control_a", "control_b")
FORBIDDEN_SOURCE = ("dgp.yaml", "labels.ndjson", "injections.ndjson") + DRIFT_TYPES
CONSTANT_FIELDS = ("source", "model_id", "artefact_sha256", "executed_version", "fallback", "latency_ms",
                   "synthetic")
INDEX_FIELDS = {"schema", "drill_run_id", "created_at", "n_batches", "rows_per_batch", "label_delay_batches",
                "thresholds_sha256", "reference_sha256", "synthetic", "objects"}
OBJECT_FIELDS = {"path", "sha256", "bytes", "rows"}
LABEL_FIELDS = {"request_id", "label_observed", "labelled_at"}
# drill/<id>/batches, labels (00 to 56: later labels are never due) and the index.
MONITOR_KEY = re.compile(r"(batches/batch-[0-5][0-9]|labels/batch-([0-4][0-9]|5[0-6]))\.ndjson|index\.json")
RESULT_KEYS = {"result/b19-live.ndjson", "result/live-detail-v1.ndjson"}
# One control stream and one stream per drift type (the offline subset of stream-v1).
CONTROL = 0
DRIFT = (60, 80, 100, 120, 140, 160)


def need(name):
    """Import a module of the brief, or skip when its file does not exist."""
    path = ROOT / (name.replace(".", "/") + ".py")
    if not path.is_file():
        pytest.skip(f"not run: {path.relative_to(ROOT).as_posix()} does not exist")
    return importlib.import_module(name)


def drill_tool():
    path = ROOT / "tools" / "drill.py"
    if not path.is_file():
        pytest.skip("not run: tools/drill.py does not exist")
    if str(path.parent) not in sys.path:
        sys.path.append(str(path.parent))
    return importlib.import_module("drill")


def must_fail(case, check, *args):
    with pytest.raises(AssertionError, match=case):
        check(*args)


# --- L1, L2: code and package ------------------------------------------------------------------------

def check_sources(sources, case="L1"):
    """`sources` is {file name: text} of code that ships with the monitor."""
    for name, text in sources.items():
        for node in ast.walk(ast.parse(text)):
            modules = []
            if isinstance(node, ast.Import):
                modules = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom):
                modules = [node.module or ""] + [a.name for a in node.names]
            elif isinstance(node, ast.Constant) and isinstance(node.value, str):
                modules = [node.value]
            for module in modules:
                assert module.split(".")[0] not in ("b19_stream", "b19_score"), f"{case}: {name} uses {module}"
        for word in FORBIDDEN_SOURCE:
            assert word not in text, f"{case}: {name} names {word}"


def monitor_sources():
    folder = ROOT / "b19_monitor"
    if not folder.is_dir():
        pytest.skip("not run: b19_monitor/ does not exist")
    # demo.py is the only file that may read the injection manifest; it is not in the zip.
    return {p.name: p.read_text(encoding="utf-8") for p in sorted(folder.glob("*.py")) if p.name != "demo.py"}


def test_leak_L1_monitor_code():
    sources = monitor_sources()
    check_sources(sources)
    for planted in ("\nimport b19_stream.layout\n", "\nfrom b19_score import score\n", '\nPATH = "dgp.yaml"\n'):
        must_fail("L1", check_sources, {**sources, "constants.py": sources["constants.py"] + planted})


def check_zip(path):
    with zipfile.ZipFile(path) as archive:
        sources = {}
        for name in archive.namelist():
            top, base = name.split("/")[0], name.split("/")[-1]
            assert top not in ("b19_stream", "b19_score", "fixtures", "tests"), f"L2: {name} in the zip"
            assert base not in ("dgp.yaml", "injections.ndjson", "demo.py", "scorer.py", "baselines.py") \
                or top not in ("b19_monitor", "plan", base), f"L2: {name} in the zip"
            assert not base.endswith("labels.ndjson"), f"L2: {name} in the zip"
            if top == "b19_monitor" and base.endswith(".py"):
                sources[name] = archive.read(name).decode("utf-8")
    check_sources(sources, "L2")


def package_names(script):
    """The files build_package.sh copies, read from its two `for name in` loops."""
    loops = re.findall(r"for name in ([^;]+); do\s*\n\s*cp \"\$brief/(b19_monitor|plan)/\$name\.(py|json)\"", script)
    names = [f"{folder}/{name}.{suffix}" for words, folder, suffix in loops for name in words.split()]
    assert names, "L2: no file list found in build_package.sh"
    return names


@lru_cache(maxsize=None)
def body_of(name):
    """Read each packaged file once for the five zips of test_L2."""
    source = ROOT / name
    # plan/*.json are calibration outputs; only their names matter here.
    return source.read_bytes() if source.is_file() else b"{}"


def make_zip(path, names, extra=None):
    with zipfile.ZipFile(path, "w") as archive:
        for name in names:
            archive.writestr(name, body_of(name))
        for name, body in (extra or {}).items():
            archive.writestr(name, body)
    return path


def test_L2_package(tmp_path):
    script_path = ROOT / "tools" / "build_package.sh"
    if not script_path.is_file():
        pytest.skip("not run: tools/build_package.sh does not exist")
    script = script_path.read_text(encoding="utf-8")
    names = package_names(script)
    assert all((ROOT / n).is_file() for n in names if n.endswith(".py")), "L2: a listed module is missing"
    check_zip(make_zip(tmp_path / "ok.zip", names))
    for built in sorted((ROOT / "build").rglob("19-monitor.zip")):
        check_zip(built)
    for i, bad in enumerate(("b19_monitor/demo.py", "plan/dgp.yaml", "b19_stream/layout.py")):
        must_fail("L2", check_zip, make_zip(tmp_path / f"bad{i}.zip", names, {bad: ""}))
    # The script's own check over the finished stage.
    pattern = re.search(r"grep -Ei '([^']+)'", script).group(1)
    forbidden = re.compile(pattern, re.IGNORECASE)
    assert not [n for n in names if forbidden.search(n)], "L2: the script rejects its own file list"
    for bad in ("b19_monitor/demo.py", "plan/dgp.yaml", "plan/injections.ndjson"):
        assert forbidden.search(bad) or bad.endswith("injections.ndjson") and forbidden.search("inject"), \
            f"L2: build_package.sh lets {bad} through"


# --- data shared by L3 and L9 ------------------------------------------------------------------------

@pytest.fixture(scope="module")
def stub(tmp_path_factory):
    """Model, reference summary and thresholds files from the stub, and the scored stub stream 0."""
    generate = need("b19_stream.generate")
    train = need("b19_score.train_standin")
    build_reference = need("b19_score.build_reference")
    delayed = need("b19_score.delayed_labels")
    scorer = need("b19_monitor.scorer")
    monitor = need("b19_monitor.monitor")
    reference_module = need("b19_monitor.reference")
    canonical = need("b19_monitor.canonical")

    folder = tmp_path_factory.mktemp("stub")
    taskset = "stream-stub-v1"
    tasks, labels = generate.generate_reference(taskset)
    train.save(train.train(tasks, labels), folder / "model.json")
    model = scorer.load_model(folder / "model.json")
    build_reference.save(build_reference.build(tasks, labels, model), folder / "reference.json")
    thresholds = {k: v for k, v in monitor.DEFAULT_THRESHOLDS.items() if k != "sha256"}
    (folder / "thresholds.json").write_bytes(canonical.dumps_line(thresholds))

    batches = []
    for number, (tasks, truth) in enumerate(generate.generate_stream(taskset, 0)):
        rows = scorer.score_tasks(model, tasks, taskset)
        batches.append((rows, delayed.for_batch(taskset, rows, truth, number)))
    return {
        "taskset": taskset, "folder": folder, "model": model, "batches": batches, "monitor": monitor,
        "reference_module": reference_module,
        "reference": reference_module.load_reference(folder / "reference.json"),
        "thresholds": monitor.load_thresholds(folder / "thresholds.json"),
    }


def replay(stub, batches):
    """Per batch: (state after it, its alarms), with the labels of batch n - 3 given at batch n."""
    state, out = None, []
    for n, (rows, _) in enumerate(batches):
        due = batches[n - 3][1] if n >= 3 else []
        state, alarms = stub["monitor"].process_batch(n, rows, due, state, stub["thresholds"], stub["reference"])
        out.append((state, alarms))
    return out


# --- L3: what the monitor opens ----------------------------------------------------------------------

_opened = None


def _audit(event, args):
    if _opened is not None and event == "open" and isinstance(args[0], (str, bytes)):
        _opened.append(args[0].decode() if isinstance(args[0], bytes) else args[0])


sys.addaudithook(_audit)


def check_opened(function, allowed):
    global _opened
    _opened = []
    try:
        function()
    finally:
        opened, _opened = _opened, None
    libraries = [Path(p).resolve() for p in (sys.prefix, sys.base_prefix, sys.exec_prefix)]
    for name in opened:
        path = Path(name).resolve()
        if path in allowed or path.suffix in (".py", ".pyc", ".so", ".pyd"):
            continue
        # Lazy imports may read library files; nothing of the repository may hide under them.
        if any(path.is_relative_to(lib) for lib in libraries) and not path.is_relative_to(ROOT):
            continue
        raise AssertionError(f"L3: the monitor opened {path.name}")


def test_L3_files_opened_at_run_time(stub, tmp_path):
    folder = stub["folder"]
    allowed = {(folder / "thresholds.json").resolve(), (folder / "reference.json").resolve()}

    def run():
        loaded = dict(stub,
                      thresholds=stub["monitor"].load_thresholds(folder / "thresholds.json"),
                      reference=stub["reference_module"].load_reference(folder / "reference.json"))
        replay(loaded, stub["batches"])

    check_opened(run, allowed)
    manifest = tmp_path / "injections.ndjson"
    manifest.write_bytes(b"{}\n")

    def cheating():
        run()
        manifest.read_bytes()

    must_fail("L3", check_opened, cheating, allowed)


# --- L4 to L8, L10: the drill packages ---------------------------------------------------------------

class FakeS3:
    class Missing(Exception):
        response = {"Error": {"Code": "NoSuchKey"}}

    def __init__(self):
        self.objects = {}

    def put_object(self, Bucket, Key, Body, **condition):
        self.objects[Key] = bytes(Body)

    def get_object(self, Bucket, Key):
        raise self.Missing()


def rebuilt_files(s, model):
    """The batch and label files of one stream; runs in a worker process."""
    return drill_tool().rebuild(s, model)[1:]


@pytest.fixture(scope="module")
def packages(stub):
    """{stream index: every object run_drill writes for that stream}, through the real drill code."""
    drill = drill_tool()
    layout = need("b19_stream.layout")
    streams = (CONTROL,) + DRIFT
    # The streams are independent and take most of the time of this module, so they are rebuilt side by side.
    with ProcessPoolExecutor(min(len(streams), os.cpu_count() or 1),
                             mp_context=multiprocessing.get_context("spawn")) as pool:
        files = list(pool.map(rebuilt_files, streams, [stub["model"]] * len(streams)))
    out = {}
    for s, (batches, labels) in zip(streams, files, strict=True):
        clock = [datetime.datetime(2027, 2, 1, tzinfo=datetime.timezone.utc)]

        def sleep(seconds):
            clock[0] += datetime.timedelta(seconds=seconds)

        meta = {"mode": "eight", "position": 1, "stream_id": layout.stream_id("stream-v1", s),
                "alerts_offline": [], "taskset_sha256": "0" * 64, "plan_sha256": "1" * 64,
                "thresholds_sha256": stub["thresholds"]["sha256"], "reference_sha256": stub["reference"]["sha256"]}
        s3 = FakeS3()
        row, _ = drill.run_drill(s3, "bucket", meta, batches, labels, "b19-20270201T000000Z-0000abcd",
                                 "0" * 40, now=lambda: clock[0], sleep=sleep)
        prefix = f"drill/{row['task_id']}/"
        assert all(key.startswith(prefix) for key in s3.objects), "L4: a write outside the run prefix"
        out[s] = {"id": row["task_id"], "objects": {k[len(prefix):]: v for k, v in s3.objects.items()}}
    return out


def visible(package):
    """What the monitor role may read."""
    return {k: v for k, v in package["objects"].items() if not k.startswith("result/")}


def rows_of(package, kind):
    return [json.loads(line) for key, body in sorted(package["objects"].items())
            if key.startswith(kind + "/") for line in body.splitlines()]


def check_keys(keys):
    for key in keys:
        assert MONITOR_KEY.fullmatch(key) or key in RESULT_KEYS, f"L4: unexpected key {key}"


def test_L4_keys(packages):
    for package in packages.values():
        # Labels 57 to 59 have their own test below, so that one disagreement does not hide the others.
        keys = [k for k in package["objects"] if not re.fullmatch(r"labels/batch-5[789]\.ndjson", k)]
        check_keys(keys)
        for bad in ("batches/concept_swap-00.ndjson", "manifest.json", "labels/batch-60.ndjson"):
            must_fail("L4", check_keys, keys + [bad])


def test_L4_no_label_file_that_is_never_due(packages):
    check_keys(packages[CONTROL]["objects"])


def stream_ids():
    layout = need("b19_stream.layout")
    return [layout.stream_id("stream-v1", s) for s in range(180)]


def check_index(raw, ids):
    index = json.loads(raw)
    assert set(index) == INDEX_FIELDS, f"L5: index fields {sorted(set(index) ^ INDEX_FIELDS)}"
    for item in index["objects"]:
        assert set(item) == OBJECT_FIELDS, "L5: object entry fields"
        assert MONITOR_KEY.fullmatch(item["path"]) or re.fullmatch(r"labels/batch-5[789]\.ndjson", item["path"]), \
            f"L5: index lists {item['path']}"
    text = raw.decode("utf-8")
    for word in DRIFT_TYPES + SPLIT_NAMES + ("onset", "channel", "stream_id") + tuple(ids):
        assert word not in text, f"L5: the index names {word}"


def test_L5_index(packages):
    ids = stream_ids()
    for package in packages.values():
        check_index(package["objects"]["index.json"], ids)
    index = json.loads(packages[CONTROL]["objects"]["index.json"])
    for field, value in (("stream_id", ids[0]), ("onset", 11)):
        must_fail("L5", check_index, json.dumps({**index, field: value}).encode(), ids)


def check_summary(data, ids, case="L5"):
    text = json.dumps(data)
    for word in DRIFT_TYPES + SPLIT_NAMES + ("onset", "stream_id") + tuple(ids):
        assert word not in text, f"{case}: the file names {word}"


def test_L5_thresholds_summary_and_state(stub):
    ids = stream_ids()
    files = [json.loads((stub["folder"] / "reference.json").read_bytes()), stub["thresholds"], replay(stub, stub["batches"])[-1][0]]
    for name in ("thresholds-v1.json", "reference-summary-v1.json"):
        if (ROOT / "plan" / name).is_file():
            files.append(json.loads((ROOT / "plan" / name).read_bytes()))
    for data in files:
        # The thresholds record where the limits came from. That one split name says nothing about a run.
        if "calibration_split" in data:
            assert data["calibration_split"] == "control_a"
            data = {k: v for k, v in data.items() if k != "calibration_split"}
        check_summary(data, ids)
    must_fail("L5", check_summary, {**files[2], "stream_id": ids[0]}, ids)


def request_fields():
    if not SCHEMA.is_file():
        pytest.skip("not run: the inference-log schema of Brief 16 does not exist")
    return set(json.loads(SCHEMA.read_bytes())["$defs"]["request"]["required"])


def check_rows(rows, fields):
    for row in rows:
        assert set(row) == fields, f"L6: row fields {sorted(set(row) ^ fields)}"
        assert row["source"] == "drill", "L6: source is not drill"


def test_L6_batch_rows(packages):
    fields = request_fields()
    for package in packages.values():
        check_rows(rows_of(package, "batches"), fields)
    row = rows_of(packages[CONTROL], "batches")[0]
    for extra in ("split", "summary", "group_id", "fault_class", "bayes_p"):
        must_fail("L6", check_rows, [{**row, extra: "x"}], fields)


def check_labels(rows):
    constants = need("b19_monitor.constants")
    for row in rows:
        assert set(row) == LABEL_FIELDS, f"L7: label fields {sorted(set(row) ^ LABEL_FIELDS)}"
        assert row["label_observed"] in constants.CLASSES + ("unseen",), "L7: unknown label value"


def test_L7_label_rows(packages):
    for package in packages.values():
        check_labels(rows_of(package, "labels"))
    row = rows_of(packages[CONTROL], "labels")[0]
    must_fail("L7", check_labels, [{**row, "fault_class": "queue_lag"}])
    must_fail("L7", check_labels, [{**row, "label_observed": "unseen_class"}])


def shape_of(package):
    """Everything that has to be the same in a control and in a drift package."""
    objects = visible(package)
    index = json.loads(objects["index.json"])
    batch_rows = rows_of(package, "batches")
    return {
        "keys": sorted(objects),
        "lines": {k: v.count(b"\n") for k, v in objects.items() if k != "index.json"},
        "times": [r["occurred_at"] for r in batch_rows],
        "label_times": [r["labelled_at"] for r in rows_of(package, "labels")],
        "constant": sorted({json.dumps([r[f] for f in CONSTANT_FIELDS]) for r in batch_rows}),
        "index": {k: index[k] for k in INDEX_FIELDS - {"drill_run_id", "created_at", "objects"}},
    }


def check_alike(want, other, ids):
    """``want`` is the shape of the control package, computed once by the caller."""
    got = shape_of(other)
    for name in want:
        assert got[name] == want[name], f"L8: {name} differs from the control package"
    blob = b"".join(visible(other).values())
    for word in DRIFT_TYPES + SPLIT_NAMES + tuple(ids):
        assert word.encode() not in blob, f"L8: the bytes name {word}"


def test_L8_control_and_drift_look_alike(packages):
    ids = stream_ids()
    control = shape_of(packages[CONTROL])
    for s in DRIFT:
        check_alike(control, packages[s], ids)
    objects = packages[DRIFT[0]]["objects"]
    first = objects["batches/batch-00.ndjson"]
    row = json.loads(first.split(b"\n")[0])
    for key, body in (
        ("batches/batch-60.ndjson", first),
        ("batches/batch-00.ndjson", first.replace(row["occurred_at"].encode(), b"2027-01-04T00:00:01Z", 1)),
        ("batches/batch-00.ndjson", first.replace(row["request_id"].encode(), ids[DRIFT[0]].encode(), 1)),
    ):
        must_fail("L8", check_alike, control, {"objects": {**objects, key: body}}, ids)


# --- L9: label delay ---------------------------------------------------------------------------------

def test_L9_label_delay(stub):
    batches = stub["batches"]
    b = 4
    for rows, labels in batches:
        day = datetime.date.fromisoformat(rows[0]["occurred_at"][:10]) + datetime.timedelta(days=3)
        assert {x["labelled_at"] for x in labels} == {f"{day}T00:00:00Z"}, "L9: a label is stamped too early"

    changed = copy.deepcopy(batches)
    for label in changed[b][1]:
        label["label_observed"] = "queue_lag" if label["label_observed"] != "queue_lag" else "crash_loop"
    before, after = replay(stub, batches), replay(stub, changed)
    assert before[:b + 3] == after[:b + 3], "L9: a label changed an output before batch b + 3"
    assert before[b + 3] != after[b + 3], "L9: the labels of batch b are never used"

    state = before[b + 1][0]
    with pytest.raises(ValueError, match="dated after|earlier than"):
        stub["monitor"].process_batch(b + 2, batches[b + 2][0], batches[b][1], state,
                                      stub["thresholds"], stub["reference"])


# --- L10: run IDs ------------------------------------------------------------------------------------

def check_run_id(run_id, ids):
    assert re.fullmatch(r"dr-\d{8}T\d{6}Z-[0-9a-f]{8}", run_id), "L10: wrong shape of the run ID"
    suffix = run_id.rsplit("-", 1)[1]
    assert not any(i.startswith(suffix) for i in ids), "L10: the run ID carries part of a stream ID or hash"


def test_L10_run_id(packages, stub, monkeypatch):
    drill = drill_tool()
    handler = need("b19_monitor.handler")
    ids = stream_ids() + [stub["thresholds"]["sha256"], stub["reference"]["sha256"]]
    for package in packages.values():
        check_run_id(package["id"], ids)
        assert handler.RUN_ID.fullmatch(package["id"]), "L10: the monitor does not accept the drill's run ID"
    monkeypatch.setattr(drill.secrets, "token_hex", lambda n: "5eedf00d"[: 2 * n])
    moment = datetime.datetime(2027, 2, 1, tzinfo=datetime.timezone.utc)
    assert drill.new_id("dr", moment).endswith("-5eedf00d"), "L10: the suffix is not from the system generator"
    good = "dr-20270201T000000Z-5eedf00d"
    must_fail("L10", check_run_id, good + "-concept_swap", ids)
    must_fail("L10", check_run_id, good[:-8] + ids[0][:8], ids)
    assert not handler.RUN_ID.fullmatch(good + "-concept_swap"), "L10: the monitor accepts a suffix"
