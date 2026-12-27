"""Pure parts of b17_train and publishing against in-memory fakes. No training stack, no AWS."""
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from b17_data.canonical import dumps, sha256_hex
from b17_train import features, gates, publish
from b17_train.canonical_onnx import canonical_sha256
from b17_train.splits import group_folds


def test_group_folds_keep_groups_together():
    groups = [f"g{i // 4}" for i in range(48)]
    folds = group_folds(groups, 5, 1)
    assert folds == group_folds(groups, 5, 1)
    assert set(folds) == set(range(5))
    assert all(len({f for g, f in zip(groups, folds) if g == group}) == 1 for group in set(groups))


def test_unknown_service_gives_zeros():
    row = dict.fromkeys(features.NUMERIC, 1.5) | {"service": "new"}
    assert features.matrix([row], ["api", "db"]) == [[1.5] * 16 + [0.0, 0.0]]


def test_parity_gate():
    assert gates.parity_check([1], [[0.2, 0.8]], [1], [[0.2, 0.8 + 1e-7]])["rows"] == 1
    for labels, probs in (([0], [[0.2, 0.8]]), ([1], [[0.2, 0.801]]), ([1], [[0.2, float("nan")]])):
        with pytest.raises(gates.GateError):
            gates.parity_check([1], [[0.2, 0.8]], labels, probs)


def test_no_pickle_gate(tmp_path):
    (tmp_path / "ok.py").write_text("import pickletools\n", encoding="utf-8")
    (tmp_path / "note.md").write_text("Plain text.", encoding="utf-8")
    assert gates.pickle_findings(tmp_path) == []
    # Built at run time, so that Git holds no pickle and no import of one.
    (tmp_path / "model.onnx").write_bytes(b"\x80\x04K\x01.")
    (tmp_path / "old.bin").write_bytes(b"(lp0\nI1\na.")
    (tmp_path / "bad.py").write_text("import " + "joblib\n", encoding="utf-8")
    findings = " ".join(gates.pickle_findings(tmp_path))
    assert all(name in findings for name in ("model.onnx", "old.bin", "bad.py"))
    with pytest.raises(gates.GateError):
        gates.require_no_pickle(tmp_path)


def _fake_model(weight, name="a"):
    attr = SimpleNamespace(name="alpha", type=1, f=weight)
    node = SimpleNamespace(domain="", op_type="Scaler", attribute=[attr], input=["x"])
    return SimpleNamespace(graph=SimpleNamespace(node=[node], initializer=[]), name=name)


def test_canonical_hash_ignores_noise_beyond_six_digits():
    base = canonical_sha256(_fake_model(0.1234567), to_array=lambda t: t)
    assert base == canonical_sha256(_fake_model(0.12345671, "b"), to_array=lambda t: t)
    assert base != canonical_sha256(_fake_model(0.1235), to_array=lambda t: t)


class ApiError(Exception):
    def __init__(self, code):
        super().__init__(code)
        self.response = {"Error": {"Code": code}}


class Store:
    """S3 and DynamoDB in memory; fails once after `stop_after` successful writes."""

    def __init__(self, stop_after=None):
        self.objects, self.order, self.items, self.stop_after = {}, [], {}, stop_after

    def _written(self):
        if self.stop_after == len(self.order) + len(self.items):
            self.stop_after = None
            raise ConnectionError("stopped")

    def put_object(self, Bucket, Key, Body, IfNoneMatch):
        assert IfNoneMatch == "*"
        if Key in self.objects:
            raise ApiError("PreconditionFailed")
        self.objects[Key] = Body
        self.order.append(Key)
        self._written()

    def get_object(self, Bucket, Key):
        return {"Body": SimpleNamespace(read=lambda: self.objects[Key])}

    def put_item(self, TableName, Item, ConditionExpression):
        key = (Item["model_id"]["S"], Item["item_id"]["S"])
        if key in self.items:
            raise ApiError("ConditionalCheckFailedException")
        self.items[key] = Item
        self._written()


def _trained(tmp_path, created_at="2027-01-12T10:00:00Z"):
    model, oof, bundle = b"onnx-bytes", b"{}\n", b"model bundle"
    out = tmp_path / "out"
    out.mkdir(exist_ok=True)
    manifest = {
        "model_id": "triage-clf", "artefact_sha256": sha256_hex(model), "canonical_sha256": "a" * 64,
        "snapshot_id": "b" * 16, "git_commit": "c" * 40, "created_at": created_at,
        "attestation_sha256": "0" * 64, "files": [{"path": f"oof-{sha256_hex(oof)}.ndjson"}]}
    (out / "model.onnx").write_bytes(model)
    (out / "oof.ndjson").write_bytes(oof)
    (out / "manifest.json").write_text(dumps(manifest), encoding="utf-8")
    (tmp_path / "model.jsonl").write_bytes(bundle)
    (tmp_path / "manifest.jsonl").write_bytes(b"manifest bundle")
    publish.set_attestation(out, tmp_path / "model.jsonl")
    return out, tmp_path / "model.jsonl", tmp_path / "manifest.jsonl"


def _publish(store, paths):
    return publish.publish_model(*paths, store, store, "bucket", "table")


def test_publish_order_and_item(tmp_path):
    store = Store()
    item = _publish(store, _trained(tmp_path))
    names = [key.rsplit("/", 1)[1].split("-")[0] for key in store.order]
    assert names == ["model.onnx", "oof", "attestation", "attestation", "manifest.json"]
    assert item["status"] == "candidate" and item["manifest_key"] == store.order[-1]
    assert len(store.items) == 1


@pytest.mark.parametrize("stop_after", range(1, 7))
def test_publish_again_after_a_stop(tmp_path, stop_after):
    store = Store(stop_after)
    with pytest.raises(ConnectionError):
        _publish(store, _trained(tmp_path))
    # The second run of the job trains again: same model, later created_at.
    item = _publish(store, _trained(tmp_path, "2027-01-12T11:00:00Z"))
    assert len(store.order) == 5 and len(store.items) == 1
    stored = json.loads(store.objects[item["manifest_key"]])
    assert item["created_at"] == stored["created_at"]


def test_publish_refuses_a_changed_model(tmp_path):
    store = Store()
    paths = _trained(tmp_path)
    (paths[0] / "model.onnx").write_bytes(b"flipped")
    with pytest.raises(publish.PublishError):
        _publish(store, paths)
    assert not store.objects and not store.items


def test_publish_snapshot_manifest_last(tmp_path):
    data = b"{}\n"
    (tmp_path / "train.ndjson").write_bytes(data)
    (tmp_path / "manifest.json").write_text(dumps(
        {"snapshot_id": "b" * 16, "files": [{"path": "train.ndjson", "sha256": sha256_hex(data)}]}),
        encoding="utf-8")
    store = Store()
    publish.publish_snapshot(tmp_path, store, "bucket")
    publish.publish_snapshot(tmp_path, store, "bucket")
    assert [key.rsplit("/", 1)[1] for key in store.order] == ["train.ndjson", "manifest.json"]


def test_training_never_writes_the_alias_item(tmp_path):
    # IAM cannot tell items of one model apart, so only the code keeps the train role off alias#live.
    store = Store()
    _publish(store, _trained(tmp_path))
    assert [item for _, item in store.items] and all(item.startswith("version#") for _, item in store.items)
    source = (Path(publish.__file__)).read_text(encoding="utf-8")
    assert "alias#" not in source and "update_item" not in source


def test_training_on_the_stub_end_to_end(tmp_path):
    """The real stack: parity of both kinds, deterministic bytes, a manifest that fits its schema."""
    for name in ("numpy", "sklearn", "skl2onnx", "onnx", "onnxruntime"):
        pytest.importorskip(name)
    jsonschema = pytest.importorskip("jsonschema")
    from b17_data import snapshot
    from b17_train import train

    root = Path(__file__).resolve().parents[1]
    taskset_dir = root / "tests" / "fixtures" / "triage-stub"
    snapshot.build(taskset_dir, tmp_path / "snapshot", "c" * 40)
    first, second = (train.run(tmp_path / "snapshot", tmp_path / name, "c" * 40,
                               root / "requirements.txt", taskset_dir) for name in ("a", "b"))
    schema = json.loads((root / "contracts" / "model-manifest-v1.schema.json").read_bytes())
    jsonschema.validate(first, schema)
    assert first["artefact_sha256"] == second["artefact_sha256"]
    assert first["canonical_sha256"] == second["canonical_sha256"]
