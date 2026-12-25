"""The handler (fake AWS, real monitor, stub set) raises exactly the alarms of the offline replay.

Offline reads the committed files of fixtures/stub; live gets the bytes that `drill.rebuild` writes.
Model, reference summary and thresholds are built here from the stub reference rows: plan/ has none yet.
Only the stub set is read, never stream-v1.
"""

import hashlib
import json
from functools import lru_cache
from pathlib import Path

import pytest
from test_handler import BUCKET, NOW, RUN, FakeCloudWatch, FakeS3, FakeSSM

from b19_monitor import canonical, constants, handler, monitor, reference, scorer
from b19_score import build_reference, offline, train_standin
from b19_stream import layout
from tools import drill

STUB = Path(__file__).resolve().parents[1] / "fixtures" / "stub"
TASKSET = layout.STUB_TASKSET_ID
STREAMS = range(len(layout.STUB_STREAMS))
N_BATCHES = 12
FAULT_BATCH = 2  # before the onset of both stub streams


def read_rows(name):
    """Rows of one committed stub file, after its hash is checked against SHA256SUMS."""
    body = (STUB / name).read_bytes()
    sums = dict(line.split()[::-1] for line in (STUB / "SHA256SUMS").read_text(encoding="utf-8").splitlines())
    assert hashlib.sha256(body).hexdigest() == sums[name]
    return [json.loads(line) for line in body.splitlines()]


def stub_batches(s):
    stream_id = layout.stream_id(TASKSET, s)
    tasks, labels = (read_rows(f"data/{stream_id}.{kind}.ndjson") for kind in ("tasks", "labels"))
    assert len(tasks) == len(labels) == N_BATCHES * layout.BATCH_SIZE
    size = layout.BATCH_SIZE
    return [(tasks[i:i + size], labels[i:i + size]) for i in range(0, len(tasks), size)]


@pytest.fixture(scope="module")
def plan(tmp_path_factory):
    """A plan/ folder under a temporary directory, in the file names the handler reads."""
    folder = tmp_path_factory.mktemp("plan")
    tasks, labels = (read_rows(f"data/reference.{kind}.ndjson") for kind in ("tasks", "labels"))
    model_sha = train_standin.save(train_standin.train(tasks, labels), folder / "standin-model-v1.json")
    model = scorer.load_model(folder / "standin-model-v1.json", model_sha)
    reference_sha = build_reference.save(
        build_reference.build(tasks, labels, model), folder / "reference-summary-v1.json"
    )
    # The uncalibrated limits of the brief, bound to this reference and model.
    limits = {key: value for key, value in monitor.DEFAULT_THRESHOLDS.items() if key != "sha256"}
    limits.update(reference_summary_sha256=reference_sha, model_sha256=model_sha)
    (folder / "thresholds-v1.json").write_bytes(canonical.dumps_line(limits))
    return {
        "folder": folder,
        "model": model,
        "reference": reference.load_reference(folder / "reference-summary-v1.json", reference_sha),
        "thresholds": monitor.load_thresholds(folder / "thresholds-v1.json"),
    }


@pytest.fixture(autouse=True)
def handler_reads_the_test_plan(plan, monkeypatch):
    monkeypatch.setattr(handler, "PLAN_DIR", plan["folder"])


@pytest.fixture(scope="module")
def replay(plan):
    """s -> (offline alarms, offline final state, batch files, label files)."""

    @lru_cache(maxsize=None)
    def of(s):
        alarms, state = offline.run_stream(
            iter(stub_batches(s)), plan["model"], plan["reference"], plan["thresholds"], TASKSET
        )
        pairs, batches, labels = drill.rebuild(s, plan["model"], TASKSET)
        drill.check_manifest(pairs, (STUB / "manifest.json").read_text(encoding="utf-8"))
        return alarms, state, batches, labels

    return of


def seed(s3, plan, batches, labels):
    """The objects of one run as the drill writes them, for the 12 batches of a stub stream."""
    files = {f"batches/batch-{b:02d}.ndjson": body for b, body in enumerate(batches)}
    files.update({f"labels/batch-{b:02d}.ndjson": body for b, body in enumerate(labels[:-handler.LABEL_DELAY])})
    for path, body in files.items():
        s3.seed(f"drill/{RUN}/{path}", body)
    index = {
        "schema": drill.INDEX_SCHEMA, "drill_run_id": RUN, "n_batches": len(batches),
        "objects": [{"path": path, "sha256": drill.sha256(body)} for path, body in sorted(files.items())],
        "thresholds_sha256": plan["thresholds"]["sha256"], "reference_sha256": plan["reference"]["sha256"],
    }
    s3.seed(f"drill/{RUN}/index.json", drill.line(index))


def make(s3, ssm=None, cloudwatch=None):
    """The handler with its own loader, so the real monitor and the files of the test plan."""
    return handler.Monitor(s3, ssm or FakeSSM(), cloudwatch or FakeCloudWatch(), bucket=BUCKET, now=lambda: NOW)


def plenty():
    return 300_000


def stops_after(batches):
    """One read of the clock before the run, then one before each batch."""
    reads = iter([300_000] * (batches + 1))
    return lambda: next(reads, 1_000)


def stored(s3, name):
    return s3.objects[f"monitor/{RUN}/{name}"][0]


def live_alarms(s3):
    return [json.loads(line) for line in stored(s3, "alerts.ndjson").splitlines()]


def assert_equals_offline(s3, alarms, state):
    live = live_alarms(s3)
    assert [(a["batch"], a["monitor"], a["channel"]) for a in live] == \
        [(a["batch"], a["monitor"], a["channel"]) for a in alarms]
    # Stronger than the promise of the plan: every field, and the state after the last batch.
    assert live == json.loads(json.dumps(alarms))
    assert json.loads(stored(s3, "state.json"))["detector_state"] == json.loads(json.dumps(state))
    result = json.loads(stored(s3, "result.json"))
    assert (result["status"], result["n_batches"]) == ("done", N_BATCHES)
    for name in handler.METRICS:
        first = next((a for a in alarms if a["monitor"] == name), None)
        assert result["n_alerts"][name] == sum(a["monitor"] == name for a in alarms)
        assert result["first_alarm"][name] == (first and {"batch": first["batch"], "channel": first["channel"]})


def test_the_stub_streams_alarm(replay):
    """Without alarms the equalities below would say little. No stub stream alarms on the predictions."""
    assert all(replay(s)[0] for s in STREAMS)
    assert {a["monitor"] for s in STREAMS for a in replay(s)[0]} == {"data-drift", "accuracy"}


def test_a_prediction_drift_alarm_equals_offline_too(plan):
    """Stream 0 with one batch of equal features, so that the third monitor alarms as well."""
    pairs = stub_batches(0)
    tasks, labels = pairs[6]
    same = {name: tasks[0][name] for name in constants.FEATURES}
    pairs[6] = ([dict(task, **same) for task in tasks], labels)
    args = (plan["model"], plan["reference"], plan["thresholds"], TASKSET)
    alarms, state = offline.run_stream(iter(pairs), *args)
    assert {a["monitor"] for a in alarms} == set(handler.METRICS)

    batches, delayed = [], []
    for batch_no, rows, due in offline.scored_batches(iter(pairs), plan["model"], TASKSET):
        batches.append(b"".join(map(canonical.dumps_line, rows)))
        if batch_no >= handler.LABEL_DELAY:
            delayed.append(b"".join(map(canonical.dumps_line, due)))
    s3 = FakeS3()
    # The labels of the last batches are never due, so there are no files for them.
    seed(s3, plan, batches, delayed + [b""] * handler.LABEL_DELAY)
    assert make(s3).invoke(stops_after(6))["runs"] == 0
    assert make(s3).invoke(plenty)["runs"] == 1
    assert_equals_offline(s3, alarms, state)


@pytest.mark.parametrize("s", STREAMS)
def test_one_pass_equals_offline(plan, replay, s):
    alarms, state, batches, labels = replay(s)
    s3, cloudwatch = FakeS3(), FakeCloudWatch()
    seed(s3, plan, batches, labels)
    assert make(s3, cloudwatch=cloudwatch).invoke(plenty) == {"status": "ok", "runs": 1}
    assert_equals_offline(s3, alarms, state)
    assert cloudwatch.sent[0] == {
        metric: sum(a["monitor"] == name for a in alarms) for name, metric in handler.METRICS.items()
    }


@pytest.mark.parametrize("s", STREAMS)
@pytest.mark.parametrize("stop_after", [1, handler.LABEL_DELAY, 7, N_BATCHES - 1])
def test_interrupted_and_resumed_equals_offline(plan, replay, s, stop_after):
    alarms, state, batches, labels = replay(s)
    s3 = FakeS3()
    seed(s3, plan, batches, labels)
    assert make(s3).invoke(stops_after(stop_after))["runs"] == 0
    assert json.loads(stored(s3, "state.json"))["next_batch"] == stop_after
    assert f"monitor/{RUN}/result.json" not in s3.objects
    assert make(s3).invoke(plenty)["runs"] == 1
    assert_equals_offline(s3, alarms, state)


@pytest.mark.parametrize("s", STREAMS)
def test_stopped_after_every_batch_equals_offline(plan, replay, s):
    alarms, state, batches, labels = replay(s)
    s3 = FakeS3()
    seed(s3, plan, batches, labels)
    for _ in range(N_BATCHES - 1):
        assert make(s3).invoke(stops_after(1))["runs"] == 0
    assert make(s3).invoke(stops_after(1))["runs"] == 1
    assert_equals_offline(s3, alarms, state)


@pytest.mark.parametrize("s", STREAMS)
def test_resume_after_a_failed_read_equals_offline(plan, replay, monkeypatch, s):
    """A hard failure: the batches since the last periodic save are computed again, alarms only once."""
    monkeypatch.setattr(handler, "SAVE_EVERY", 4)
    alarms, state, batches, labels = replay(s)
    s3 = FakeS3()
    seed(s3, plan, batches, labels)
    broken = f"drill/{RUN}/batches/batch-10.ndjson"
    s3.fail[broken] = "SlowDown"
    with pytest.raises(RuntimeError):
        make(s3).invoke(plenty)
    assert json.loads(stored(s3, "state.json"))["next_batch"] == 8
    del s3.fail[broken]
    assert make(s3).invoke(plenty)["runs"] == 1
    assert_equals_offline(s3, alarms, state)


def test_a_changed_row_is_detected(plan, replay):
    """One value of one row is changed and the index hashes the changed file, so the monitor accepts it."""
    alarms, _, batches, labels = replay(0)
    lines = batches[FAULT_BATCH].splitlines(keepends=True)
    row = json.loads(lines[0])
    row["x_01"] = 1e9
    lines[0] = canonical.dumps_line(row)
    changed = list(batches)
    changed[FAULT_BATCH] = b"".join(lines)

    s3 = FakeS3()
    seed(s3, plan, changed, labels)
    make(s3).invoke(plenty)
    planted = (FAULT_BATCH, "data-drift", "x_01")
    assert planted not in [(a["batch"], a["monitor"], a["channel"]) for a in alarms]
    assert planted in [(a["batch"], a["monitor"], a["channel"]) for a in live_alarms(s3)]
    assert drill.alert_keys(live_alarms(s3)) != drill.alert_keys(alarms)

    # The comparison of the live drill says so too. n_batches differs only because a drill has 60 batches.
    result, body = json.loads(stored(s3, "result.json")), stored(s3, "alerts.ndjson")
    assert drill.compare(result, body, alarms, {})[0] == ["n_batches", "alerts"]

    clean = FakeS3()
    seed(clean, plan, batches, labels)
    make(clean).invoke(plenty)
    result, body = json.loads(stored(clean, "result.json")), stored(clean, "alerts.ndjson")
    assert drill.compare(result, body, alarms, {})[0] == ["n_batches"]


def test_a_changed_file_that_the_index_does_not_hash_is_rejected(plan, replay):
    _, _, batches, labels = replay(0)
    s3 = FakeS3()
    seed(s3, plan, batches, labels)
    s3.seed(f"drill/{RUN}/batches/batch-{FAULT_BATCH:02d}.ndjson", batches[FAULT_BATCH + 1])
    make(s3).invoke(plenty)
    result = json.loads(stored(s3, "result.json"))
    assert (result["status"], result["reason"]) == ("rejected", "hash_mismatch")
    assert f"monitor/{RUN}/alerts.ndjson" not in s3.objects


@pytest.mark.parametrize("stop_after", [None, 7])
def test_switch_off_writes_nothing(plan, replay, stop_after):
    """Off from the start, and off when an interrupted run would be resumed."""
    _, _, batches, labels = replay(0)
    s3, cloudwatch = FakeS3(), FakeCloudWatch()
    seed(s3, plan, batches, labels)
    if stop_after:
        make(s3).invoke(stops_after(stop_after))
    before, writes = dict(s3.objects), list(s3.writes)
    assert make(s3, FakeSSM("false"), cloudwatch).invoke(plenty) == {"status": "off"}
    assert s3.objects == before and s3.writes == writes and cloudwatch.sent == []
