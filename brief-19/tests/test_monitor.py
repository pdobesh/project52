"""process_batch: state, resume, edge cases, schemas and imports.

The small world of this module (hand-made model, normal features) is also used by
test_baselines.py. It is not the stream generator.
"""

import ast
import copy
import hashlib
import json
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from pathlib import Path

import jsonschema
import numpy as np
import pytest

from b19_monitor import constants, monitor, reference, scorer
from b19_score import build_reference

ROOT = Path(__file__).resolve().parents[1]
SERVICES = ("api", "auth", "billing", "search")
TASKSET = "test-world"
TH = monitor.DEFAULT_THRESHOLDS


def model():
    coef = [[0.0] * 10 for _ in range(6)]
    for k in range(6):
        coef[k][k] = 2.0
    return {
        "schema": constants.MODEL_SCHEMA,
        "model_id": constants.MODEL_ID,
        "executed_version": "1",
        "classes": list(constants.CLASSES),
        "features": list(constants.FEATURES),
        "mean": [0.0] * 10,
        "scale": [1.0] * 10,
        "coef": coef,
        "intercept": [0.0] * 6,
        "taskset_sha256": "a" * 64,
        "sha256": "b" * 64,
    }


def _hex(text):
    return hashlib.sha256(text.encode()).hexdigest()[:16]


def tasks_and_labels(seed, batch, n=200, shift=None, zeros=None, error_rate=0.2, name="s"):
    """Task lines of one batch and the observed label of each, wrong for about error_rate."""
    rng = np.random.Generator(np.random.PCG64(seed * 100_000 + batch))
    x = np.round(rng.standard_normal((n, 10)), 6)
    for feature, size in (shift or {}).items():
        x[:, constants.FEATURES.index(feature)] += size
    if zeros:
        x[:n * 3 // 10, constants.FEATURES.index(zeros)] = 0.0
    day = datetime(2027, 1, 4, tzinfo=timezone.utc) + timedelta(days=batch)
    tasks = []
    for i in range(n):
        ident = _hex(f"{name}/{seed}/{batch}/{i}")
        task = {key: float(x[i, j]) for j, key in enumerate(constants.FEATURES)}
        task.update({key: 0.5 for key in constants.FINGERPRINTS})
        task.update(
            task_id=ident,
            group_id=_hex(f"g/{ident}"),
            service=SERVICES[int(rng.integers(len(SERVICES)))],
            ts=(day + timedelta(seconds=i * 432)).strftime("%Y-%m-%dT%H:%M:%SZ"),
        )
        tasks.append(task)
    labels = []
    preds, _ = scorer.predict(model(), x) if n else ([], [])
    for task, k in zip(tasks, preds):
        wrong = rng.random() < error_rate
        labels.append(
            {
                "task_id": task["task_id"],
                "label_observed": constants.CLASSES[(int(k) + wrong) % 6],
            }
        )
    return tasks, labels


@lru_cache(maxsize=None)
def _summary():
    tasks, labels = [], []
    for b in range(100):
        t, l = tasks_and_labels(7, b, name="ref")
        tasks += t
        labels += l
    data = build_reference.build(tasks, labels, model())
    return data, tasks


def world_reference(tmp_path_factory=None):
    data, _ = _summary()
    return dict(data, sha256="c" * 64)


def reference_tasks():
    return _summary()[1]


def stream(seed=11, n_batches=8, n=200, **change):
    """[(rows, delayed label rows due at this batch)]; ``change`` applies from batch ``onset``."""
    onset = change.pop("onset", 0)
    out, labels_by_batch = [], []
    for b in range(n_batches):
        tasks, labels = tasks_and_labels(seed, b, n=n, **(change if b >= onset else {}))
        rows = scorer.score_tasks(model(), tasks, TASKSET)
        stamp = (datetime(2027, 1, 4) + timedelta(days=b + 3)).strftime("%Y-%m-%dT00:00:00Z")
        labels_by_batch.append(
            [
                {
                    "request_id": row["request_id"],
                    "label_observed": label["label_observed"],
                    "labelled_at": stamp,
                }
                for row, label in zip(rows, labels)
            ]
        )
        out.append((rows, labels_by_batch[b - 3] if b >= 3 else []))
    return out


def run(batches, ref, state=None, first=0, thresholds=TH, roundtrip=False):
    alarms, dumps = [], []
    for b, (rows, labels) in enumerate(batches, start=first):
        state, new = monitor.process_batch(b, rows, labels, state, thresholds, ref)
        dumps.append(monitor.dump_state(state))
        if roundtrip:
            state = json.loads(dumps[-1])
        alarms += new
    return state, alarms, dumps


def schema(name):
    return json.loads((ROOT / "contracts" / name).read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def ref():
    return world_reference()


@pytest.fixture(scope="module")
def shifted():
    return stream(n_batches=10, shift={"x_03": 0.8}, onset=4, error_rate=0.45)


def test_shift_is_named_and_rows_follow_the_schemas(ref, shifted):
    state, alarms, _ = run(shifted, ref)
    first = next(a for a in alarms if a["monitor"] == "data-drift" and a["batch"] >= 4)
    assert (first["batch"], first["channel"], first["direction"]) == (4, "x_03", "up")
    accuracy = [a for a in alarms if a["monitor"] == "accuracy"]
    # Batch 4 is the first changed one; its labels arrive with batch 7.
    assert accuracy[0]["batch"] == 7 and accuracy[0]["data_batch"] == 4
    for alarm in alarms:
        jsonschema.validate(alarm, schema("monitor-alarm-v1.schema.json"))
    jsonschema.validate(json.loads(monitor.dump_state(state)), schema("monitor-state-v1.schema.json"))
    for name, sample in (
        ("monitor-alarm-v1.schema.json", dict(alarms[0], extra=1)),
        ("monitor-state-v1.schema.json", dict(state, extra=1)),
    ):
        with pytest.raises(jsonschema.ValidationError):
            jsonschema.validate(sample, schema(name))


def test_quiet_stream_is_quiet_and_reproducible(ref):
    batches = stream(seed=3, n_batches=8)
    state, alarms, dumps = run(batches, ref)
    assert alarms == []
    assert state["labelled_batches"] == 5
    assert run(batches, ref, roundtrip=True)[2] == dumps
    shuffled = [(rows[::-1], labels[::-1]) for rows, labels in batches]
    assert run(shuffled, ref)[2] == dumps


@pytest.mark.parametrize("cut", [2, 5, 7])
def test_resume_after_a_stop(ref, shifted, cut):
    state, alarms, dumps = run(shifted, ref)
    half, first, _ = run(shifted[:cut], ref)
    half = json.loads(monitor.dump_state(half))
    end, second, _ = run(shifted[cut:], ref, state=half, first=cut)
    assert monitor.dump_state(end) == dumps[-1]
    assert first + second == alarms


def test_long_stream_resumes_byte_for_byte(ref):
    batches = stream(seed=4, n_batches=60, n=60, shift={"x_01": 0.1})
    _, alarms, dumps = run(batches, ref)
    for cut in (7, 20, 41):
        half, first, _ = run(batches[:cut], ref)
        half = json.loads(monitor.dump_state(half))
        _, second, rest = run(batches[cut:], ref, state=half, first=cut)
        assert rest == dumps[cut:] and first + second == alarms


def test_same_batch_twice_and_gap(ref):
    batches = stream(n_batches=2)
    state, _, _ = run(batches, ref)
    before = copy.deepcopy(state)
    again, alarms = monitor.process_batch(1, *batches[1], state, TH, ref)
    assert again == before and alarms == []
    with pytest.raises(ValueError, match="expected batch 2"):
        monitor.process_batch(3, *batches[1], state, TH, ref)
    assert state == before


def test_input_state_is_not_changed(ref):
    batches = stream(n_batches=5, shift={"x_02": 1.0})
    state, _, _ = run(batches[:4], ref)
    before = copy.deepcopy(state)
    monitor.process_batch(4, *batches[4], state, TH, ref)
    assert state == before


def test_foreign_hashes(ref):
    batches = stream(n_batches=2)
    state, _, _ = run(batches[:1], ref)
    for change in ({"thresholds_sha256": "0" * 64}, {"reference_sha256": "0" * 64}):
        with pytest.raises(ValueError):
            monitor.process_batch(1, *batches[1], dict(state, **change), TH, ref)
    with pytest.raises(ValueError, match="another reference"):
        monitor.process_batch(1, *batches[1], None, dict(TH, reference_summary_sha256="0" * 64), ref)


def test_reset_only_for_the_monitor_that_alarmed(ref):
    batches = stream(n_batches=1, shift={"x_03": 0.8, "x_07": 0.15})
    state, alarms, _ = run(batches, ref)
    assert "data-drift" in [a["monitor"] for a in alarms]
    assert all(pair == [0.0, 0.0] for pair in state["cusum"].values())


def test_cusum_without_a_test_alarm(ref):
    batches = stream(n_batches=6, shift={"x_05": 0.25})
    only_cusum = copy.deepcopy(TH)
    only_cusum["monitors"]["data-drift"]["test_limit"] = 1000.0
    _, alarms, _ = run(batches, ref, thresholds=only_cusum)
    first = next(a for a in alarms if a["monitor"] == "data-drift")
    assert (first["channel"], first["detector"], first["p_value"]) == ("x_05", "cusum", None)
    assert first["statistic"] > first["limit"] == 7.7


def test_zero_channel_names_the_feature(ref):
    state, alarms, _ = run(stream(n_batches=1, zeros="x_06"), ref)
    first = next(a for a in alarms if a["monitor"] == "data-drift")
    assert first["channel"] == "zero_or_missing"
    assert first["detail_feature"] == "x_06"
    assert first["direction"] is None


def test_missing_values(ref):
    rows, _ = stream(n_batches=1)[0]
    rows = copy.deepcopy(rows)
    for row in rows[:40]:
        row["x_02"] = None
    del rows[50]["x_01"]
    rows[51]["x_01"] = float("nan")
    state, alarms = monitor.process_batch(0, rows, [], None, TH, ref)
    assert state["counters"]["missing_values"] == 42
    assert alarms[0]["channel"] == "zero_or_missing" and alarms[0]["detail_feature"] == "x_02"
    rows[0]["x_03"] = "1.0"
    with pytest.raises(ValueError):
        monitor.process_batch(0, rows, [], None, TH, ref)


def test_unknown_category_and_channel_with_few_values(ref):
    rows = copy.deepcopy(stream(n_batches=1)[0][0])
    for row in rows[:160]:
        row["x_02"] = None
    rows[170]["service"] = "new-service"
    state, _ = monitor.process_batch(0, rows, [], None, TH, ref)
    assert state["counters"]["unknown_category"] == 1
    assert state["cusum"]["x_02"] == [0.0, 0.0]
    stats = monitor.batch_statistics(0, rows, [], [], ref)
    assert "x_02" not in stats["data"] and "x_02" not in stats["z"]


@pytest.mark.parametrize("n, partial, skipped", [(0, 0, 1), (49, 1, 1), (50, 1, 0), (199, 1, 0), (250, 0, 0)])
def test_small_and_large_batches(ref, n, partial, skipped):
    rows = stream(n_batches=1, n=n)[0][0]
    state, _ = monitor.process_batch(0, rows, [], None, TH, ref)
    assert state["next_batch"] == 1
    assert (state["counters"]["partial"], state["counters"]["skipped"]) == (partial, skipped)


def test_labels(ref):
    batches = stream(n_batches=5)
    state, _, _ = run(batches[:3], ref)
    rows, labels = batches[3]
    new, _ = monitor.process_batch(3, rows, labels[:-5], state, TH, ref)
    assert new["counters"]["labels_missing"] == 5 and new["labelled_batches"] == 1
    none, _ = monitor.process_batch(3, rows, [], state, TH, ref)
    assert none["counters"]["labels_missing"] == 200
    assert none["labelled_batches"] == 0 and none["accuracy_sum"] == 0.0
    unknown = labels + [dict(labels[0], request_id="0" * 16)]
    assert monitor.process_batch(3, rows, unknown, state, TH, ref)[0]["counters"]["labels_unmatched"] == 1
    with pytest.raises(ValueError, match="two labels"):
        monitor.process_batch(3, rows, labels + labels[:1], state, TH, ref)


def test_label_one_batch_early_fails(ref):
    batches = stream(n_batches=5)
    state, _, _ = run(batches[:3], ref)
    rows = batches[3][0]
    early = batches[4][1]  # labels of batch 1
    with pytest.raises(ValueError):
        monitor.process_batch(3, rows, early, state, TH, ref)
    # The same with a forged date: the request is still too new.
    forged = [dict(label, labelled_at=batches[3][1][0]["labelled_at"]) for label in early]
    with pytest.raises(ValueError, match="earlier than 3"):
        monitor.process_batch(3, rows, forged, state, TH, ref)


def test_duplicate_request_and_other_model(ref):
    rows = copy.deepcopy(stream(n_batches=1)[0][0])
    with pytest.raises(ValueError, match="twice"):
        monitor.process_batch(0, rows + rows[:1], [], None, TH, ref)
    rows[0]["artefact_sha256"] = "0" * 64
    with pytest.raises(ValueError, match="another model"):
        monitor.process_batch(0, rows, [], None, TH, ref)


def test_thresholds_file(tmp_path, ref):
    path = tmp_path / "thresholds.json"
    body = {k: v for k, v in TH.items() if k != "sha256"}
    path.write_bytes(json.dumps(body).encode())
    loaded = monitor.load_thresholds(path)
    assert loaded["sha256"] == hashlib.sha256(path.read_bytes()).hexdigest()
    with pytest.raises(ValueError, match="mismatch"):
        monitor.load_thresholds(path, "0" * 64)


def test_reference_file(tmp_path):
    data, _ = _summary()
    path = tmp_path / "reference.json"
    build_reference.save(data, path)
    loaded = reference.load_reference(path)
    assert loaded["sha256"] == hashlib.sha256(path.read_bytes()).hexdigest()
    assert isinstance(loaded["x_sorted"]["x_01"], np.ndarray)
    rows = stream(n_batches=1, shift={"x_03": 0.8})[0][0]
    from_file = monitor.batch_statistics(0, rows, [], [], loaded)
    direct = monitor.batch_statistics(0, rows, [], [], data)
    for name in constants.FEATURES:
        assert from_file["z"][name] == pytest.approx(direct["z"][name], abs=1e-4)
    with pytest.raises(ValueError, match="mismatch"):
        reference.load_reference(path, "0" * 64)


def imported_names(path):
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            yield from (alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            yield node.module or ""


def forbidden(path):
    return [n for n in imported_names(path) if n.split(".")[0] in ("b19_stream", "b19_score")]


def test_monitor_imports_neither_generator_nor_scoring(tmp_path):
    for path in (ROOT / "b19_monitor").glob("*.py"):
        if path.name != "demo.py":
            assert forbidden(path) == [], path.name
    planted = tmp_path / "planted.py"
    planted.write_text("from b19_stream import generate\n", encoding="utf-8")
    assert forbidden(planted)
