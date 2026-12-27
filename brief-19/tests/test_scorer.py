"""Scorer: hash check, shape check, ties, log lines and canonical bytes."""

import hashlib
import json
from pathlib import Path

import jsonschema
import numpy as np
import pytest

from b19_monitor import canonical, constants, scorer
from b19_stream import core, dgp
from test_monitor import TASKSET, model, tasks_and_labels

ROOT = Path(__file__).resolve().parents[1]
CONTRACT = ROOT.parent / "brief-16" / "contracts" / "inference-log-v1.schema.json"


def _write(tmp_path, data):
    path = tmp_path / "model.json"
    body = {k: v for k, v in data.items() if k != "sha256"}
    path.write_bytes(canonical.dumps_line(body))
    return path, hashlib.sha256(path.read_bytes()).hexdigest()


def test_load_checks_the_hash_before_anything(tmp_path):
    path, digest = _write(tmp_path, model())
    assert scorer.load_model(path, digest)["sha256"] == digest
    assert scorer.load_model(path)["sha256"] == digest
    raw = path.read_bytes()
    path.write_bytes(raw.replace(b"2.000000", b"2.000001", 1))
    with pytest.raises(ValueError, match="hash mismatch") as error:
        scorer.load_model(path, digest)
    assert str(tmp_path) not in str(error.value)


@pytest.mark.parametrize(
    "change",
    [
        {"classes": list(constants.CLASSES[::-1])},
        {"scale": [0.0] * 10},
        {"intercept": [0.0] * 5},
        {"schema": "other/v1"},
    ],
)
def test_wrong_shape_fails_even_with_a_right_hash(tmp_path, change):
    path, digest = _write(tmp_path, dict(model(), **change))
    with pytest.raises(ValueError):
        scorer.load_model(path, digest)


def test_tie_goes_to_the_earlier_class():
    index, p_max = scorer.predict(model(), np.zeros((1, 10)))
    assert index[0] == 0 and p_max[0] == pytest.approx(1 / 6)


def test_lines_follow_the_contract():
    tasks, _ = tasks_and_labels(5, 0)
    loaded = model()
    lines = scorer.score_tasks(loaded, tasks, TASKSET)
    contract = json.loads(CONTRACT.read_text(encoding="utf-8"))
    # One validator for all lines: jsonschema.validate would check the schema again for each of them.
    cls = jsonschema.validators.validator_for(contract)
    cls.check_schema(contract)
    validator = cls(contract)
    for line in lines:
        validator.validate(line)
    first = lines[0]
    assert first["request_id"] == hashlib.sha256(
        f"{TASKSET}/request/{tasks[0]['task_id']}".encode()
    ).hexdigest()[:16]
    assert first["occurred_at"] == tasks[0]["ts"]
    assert first["artefact_sha256"] == loaded["sha256"]
    assert (first["fallback"], first["latency_ms"], first["source"]) == (False, 0, "drill")
    assert not {"group_id", "variant_no", "split", "summary"} & set(first)
    assert len({line["request_id"] for line in lines}) == len(lines)
    for bad in ({"split": "drift"}, {"p_max": 1.2}, {"request_id": "0" * 15}, {"source": "sim"}):
        with pytest.raises(jsonschema.ValidationError):
            validator.validate(dict(first, **bad))


def test_missing_feature_is_an_error():
    tasks, _ = tasks_and_labels(5, 0, n=3)
    for value in (None, float("nan"), "1.0"):
        with pytest.raises(ValueError):
            scorer.score_tasks(model(), [dict(tasks[0], x_04=value)], TASKSET)
    assert scorer.score_tasks(model(), [], TASKSET) == []


def test_canonical_bytes_equal_the_generator_writer():
    tasks, labels = tasks_and_labels(5, 0, n=20)
    rows = scorer.score_tasks(model(), tasks, TASKSET)
    rows.append({"a": -0.0, "b": -1e-9, "c": "é", "d": None, "e": True, "f": 3})
    for row in tasks + labels + rows:
        assert canonical.dumps_line(row) == core.dumps_line(row)
    with pytest.raises(ValueError):
        canonical.dumps({"a": float("inf")})


def test_classes_match_the_generator():
    assert constants.CLASSES == dgp.CLASSES
    assert constants.FEATURES == dgp.SIGNALS
    assert constants.FINGERPRINTS == dgp.FINGERPRINTS
