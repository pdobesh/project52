"""Schema checks with a validator for the keywords these schemas use (standard library only)."""
import json
import re
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

from b17_data import snapshot  # noqa: E402
from b17_release import predictions, replay  # noqa: E402
from b17_rules.classes import CLASSES  # noqa: E402
from test_snapshot import COMMIT, make_tasks, write_set  # noqa: E402

KEYWORDS = {"$schema", "$id", "$defs", "$ref", "type", "required", "properties", "propertyNames",
            "additionalProperties", "items", "minItems", "minLength", "minimum", "pattern",
            "const", "enum", "anyOf", "oneOf", "title", "description", "maximum", "maxItems",
            "if", "then"}
TYPES = {"object": dict, "array": list, "string": str, "integer": int, "number": (int, float),
         "boolean": bool, "null": type(None)}


def is_type(value, name):
    if isinstance(value, bool):
        return name == "boolean"
    return isinstance(value, TYPES[name])


def valid(value, schema, root):
    assert set(schema) <= KEYWORDS, set(schema) - KEYWORDS
    if "$ref" in schema:
        return valid(value, root["$defs"][schema["$ref"].rsplit("/", 1)[1]], root)
    if "anyOf" in schema and not any(valid(value, s, root) for s in schema["anyOf"]):
        return False
    if "oneOf" in schema and sum(valid(value, s, root) for s in schema["oneOf"]) != 1:
        return False
    names = schema.get("type")
    if names and not any(is_type(value, n) for n in ([names] if isinstance(names, str) else names)):
        return False
    if "if" in schema and valid(value, schema["if"], root) and not valid(value, schema["then"], root):
        return False
    if "const" in schema and value != schema["const"]:
        return False
    if "enum" in schema and value not in schema["enum"]:
        return False
    if isinstance(value, str):
        if len(value) < schema.get("minLength", 0):
            return False
        if "pattern" in schema and not re.search(schema["pattern"], value):
            return False
    if is_type(value, "number"):
        if not schema.get("minimum", value) <= value <= schema.get("maximum", value):
            return False
    if isinstance(value, list):
        if not schema.get("minItems", 0) <= len(value) <= schema.get("maxItems", len(value)):
            return False
        return all(valid(v, schema.get("items", {}), root) for v in value)
    if isinstance(value, dict):
        if not set(schema.get("required", [])) <= set(value):
            return False
        props = schema.get("properties", {})
        extra = schema.get("additionalProperties", {})
        for key, item in value.items():
            if not valid(key, schema.get("propertyNames", {}), root):
                return False
            sub = props.get(key, extra)
            if sub is False or not valid(item, sub, root):
                return False
    return True


def schema(name):
    path = HERE.parent / "contracts" / f"{name}.schema.json"
    return json.loads(path.read_text(encoding="utf-8"))


def shared_schema(name):
    """A contract of Brief 16 (read only); a missing file fails."""
    path = HERE.parents[1] / "brief-16" / "contracts" / f"{name}.schema.json"
    return json.loads(path.read_text(encoding="utf-8"))


H, TS = "a" * 64, "2027-01-12T10:20:31Z"
MODEL = {"model_id": "triage-clf", "artefact_sha256": H, "canonical_sha256": H, "format": "onnx",
         "files": [{"path": "model.onnx", "sha256": H, "bytes": 1}], "git_commit": COMMIT,
         "workflow_ref": "o/r/.github/workflows/model-release.yml@refs/heads/main",
         "snapshot_id": "a" * 16, "taskset_sha256": H, "train_config_sha256": H, "lock_sha256": H,
         "seeds": {"cv": 1}, "parity": {"rows": 3, "max_abs_diff": 0.0},
         "metrics": {"oof_correct": 1, "oof_n": 2, "rules_correct": 1, "rules_n": 2},
         "attestation_sha256": H, "created_at": TS}
VERSION = {"model_id": "triage-clf", "artefact_sha256": H, "canonical_sha256": H,
           "snapshot_id": "a" * 16, "manifest_key": "models/triage-clf/x/manifest.json",
           "git_commit": COMMIT, "status": "candidate", "created_at": TS}
ALIAS = {"model_id": "triage-clf", "artefact_sha256": H, "version": "2",
         "previous_artefact_sha256": H, "previous_version": "1", "state": "canary",
         "run_id": "b17-20270112T101500Z-1a2b3c4d", "updated_at": TS, "revision": 3,
         "alarm_at": None, "rolled_back_at": ""}


class ContractsTest(unittest.TestCase):
    def check(self, name, good):
        root = schema(name)
        self.assertTrue(valid(good, root, root))
        self.assertFalse(valid({**good, "extra": 1}, root, root))
        for key in good:
            self.assertFalse(valid({k: v for k, v in good.items() if k != key}, root, root), key)

    def test_model_manifest(self):
        self.check("model-manifest-v1", MODEL)

    def test_registry_items(self):
        self.check("registry-item-v1", VERSION)
        self.check("registry-item-v1", ALIAS)
        root = schema("registry-item-v1")
        self.assertFalse(valid({**VERSION, "status": "live"}, root, root))

    def test_predictions_fit_brief_16(self):
        item = {"state": "live", "artefact_sha256": H}
        tasksets = {name: (H, {split: [{**make_tasks()[0], "task_id": f"{name}-{split}"}]
                               for split in splits})
                    for name, splits in predictions.SPLITS.items()}
        lines = predictions.build(SimpleNamespace(get=lambda key: item),
                                  "b17-20270112T101500Z-1a2b3c4d", tasksets, CLASSES[0],
                                  lambda tasks: [[0, 0, 1, 0, 0, 0] for _ in tasks])
        root = shared_schema("predictions-v1")
        self.assertEqual({line["arm"] for line in lines}, {"majority", "rules", "model"})
        for line in map(json.loads, predictions.to_ndjson(lines).splitlines()):
            self.assertTrue(valid(line, root, root), line)
        self.assertFalse(valid({**lines[-1], "artefact_sha256": None}, root, root))

    def test_delayed_labels_fit_brief_16(self):
        clock = SimpleNamespace(now=lambda: datetime(2027, 1, 12, 10, 20, 31, tzinfo=timezone.utc))
        (line,) = replay.delayed_labels([{"request_id": "a" * 16, "task_id": "t"}],
                                        {"t": CLASSES[0]}, clock)
        root = shared_schema("inference-log-v1")
        self.assertTrue(valid(line, root, root))
        self.assertFalse(valid({**line, "extra": 1}, root, root))

    def test_built_snapshot_manifest(self):
        with tempfile.TemporaryDirectory() as tmp:
            entry = write_set(Path(tmp, "set"), make_tasks())
            manifest = snapshot.build(Path(tmp, "set"), Path(tmp, "out"), COMMIT, entry)
        self.check("data-snapshot-v1", manifest)
        root = schema("data-snapshot-v1")
        self.assertFalse(valid({**manifest, "group_overlap": 1}, root, root))


if __name__ == "__main__":
    unittest.main()
