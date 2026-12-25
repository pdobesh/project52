"""The two drill defects that live in the package, not in the model."""
import hashlib
import json
import zipfile

import pytest

from b17_release import package
from b17_release.drill import unlisted_service_tasks
from b17_serve import handler

TASK = {name: 0.0 for name in handler.NUMERIC}
TASK.update(task_id="t1", service="api")


def build(tmp_path, name, **kw):
    base, model, manifest = tmp_path / "base.zip", tmp_path / "model.onnx", tmp_path / "manifest.json"
    package.write_zip({"a.py": b"x"}, base)
    model.write_bytes(b"model")
    manifest.write_text(json.dumps({"artefact_sha256": hashlib.sha256(b"model").hexdigest()}))
    return package.release(base, model, manifest, tmp_path / name, **kw)


class Context:
    function_version, aws_request_id = "7", "abc"


def app(tmp_path, variant):
    (tmp_path / "drill").mkdir()
    (tmp_path / "drill" / "drill.json").write_text(json.dumps({"variant": variant}))
    return handler.App(root=tmp_path, bucket="b", s3=object(), ssm=object())


def test_every_drill_run_gets_its_own_package(tmp_path):
    first = build(tmp_path, "1.zip", drill_run_id="dr-1", variant="slow")
    second = build(tmp_path, "2.zip", drill_run_id="dr-2", variant="slow")
    assert first != second
    with zipfile.ZipFile(tmp_path / "1.zip") as archive:
        assert json.loads(archive.read("drill/drill.json"))["variant"] == "slow"


def test_a_variant_needs_a_drill_run(tmp_path):
    with pytest.raises(package.PackageError):
        build(tmp_path, "1.zip", variant="crash")


def test_crash_fails_only_on_the_unlisted_service(tmp_path):
    broken = app(tmp_path, "crash")
    broken.handle({"source": "drill", "tasks": [TASK]}, Context())
    with pytest.raises(KeyError):
        broken.handle({"source": "drill", "tasks": unlisted_service_tasks([TASK])}, Context())


def test_slow_waits_once_per_invocation(tmp_path):
    slow, waits = app(tmp_path, "slow"), []
    slow.sleep = waits.append
    slow.handle({"source": "drill", "tasks": [TASK, TASK]}, Context())
    assert waits == [handler.SLOW_S]
