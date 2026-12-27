import json
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from b17_data.canonical import sha256_hex  # noqa: E402
from b17_release import package  # noqa: E402

# Runs the handler of an unpacked zip. numpy and onnxruntime are stand-ins: this checks the packaging
# and the model path of the handler, not a real ONNX graph.
RUN = r"""
import json, sys, types
sys.path.insert(0, sys.argv[1])
numpy = types.ModuleType("numpy")
numpy.float32 = float
numpy.array = lambda data, dtype=None: data

class Probabilities(list):
    shape = (1, 6)

class Session:
    def __init__(self, data, providers):
        pass
    def get_inputs(self):
        return [types.SimpleNamespace(name="features"), types.SimpleNamespace(name="service")]
    def run(self, outputs, feed):
        return [Probabilities([[0.0, 0.9, 0.1, 0.0, 0.0, 0.0]])]

runtime = types.ModuleType("onnxruntime")
runtime.InferenceSession = Session
sys.modules.update(numpy=numpy, onnxruntime=runtime)
from b17_serve import handler

class Ssm:
    def get_parameter(self, Name):
        return {"Parameter": {"Value": "true"}}

class S3:
    def put_object(self, **arguments):
        pass

line = {name: 0.0 for name in handler.NUMERIC}
line.update(task_id="50b94e51fabf4f25", service="api")
app = handler.App(ssm=Ssm(), s3=S3(), bucket="runs")
context = types.SimpleNamespace(function_version="1", aws_request_id="a")
print(json.dumps(app.handle({"source": "replay", "tasks": [line]}, context)["results"][0]))
"""


class PackageTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.tmp = Path(folder.name)

    def base(self, name):
        staged = self.tmp / name
        package.stage("model", staged)
        target = self.tmp / f"{name}.zip"
        return target, package.zip_folder(staged, target)

    def model(self, digest=None):
        onnx, manifest = self.tmp / "model.onnx", self.tmp / "manifest.json"
        onnx.write_bytes(b"stub model")
        manifest.write_text(json.dumps(
            {"model_id": "triage-clf", "artefact_sha256": digest or sha256_hex(b"stub model")}))
        return onnx, manifest

    def run_zip(self, path):
        folder = self.tmp / f"run-{path.stem}"
        with zipfile.ZipFile(path) as archive:
            archive.extractall(folder)
        done = subprocess.run([sys.executable, "-I", "-B", "-c", RUN, str(folder)],
                              capture_output=True, text=True, check=False)
        self.assertEqual(done.returncode, 0, done.stderr)
        return json.loads(done.stdout)

    def test_two_builds_are_equal_without_and_with_a_model(self):
        first, one = self.base("one")
        second, two = self.base("two")
        self.assertEqual(one, two)
        onnx, manifest = self.model()
        self.assertEqual(package.release(first, onnx, manifest, self.tmp / "r1.zip"),
                         package.release(second, onnx, manifest, self.tmp / "r2.zip"))

    def test_packages_run_without_and_with_a_model(self):
        base, _ = self.base("base")
        self.assertTrue(self.run_zip(base)["fallback"])
        onnx, manifest = self.model()
        package.release(base, onnx, manifest, self.tmp / "release.zip")
        row = self.run_zip(self.tmp / "release.zip")
        self.assertEqual((row["fallback"], row["pred"], row["model_id"]), (False, "memory_leak", "triage-clf"))

    def test_wheel_record_with_the_interpreter_path_is_left_out(self):
        hashes = []
        for name in ("a", "b"):
            info = self.tmp / name / "numpy-1.dist-info"
            info.mkdir(parents=True)
            (info / "METADATA").write_text("Name: numpy")
            (info / "RECORD").write_text(f"../../bin/f2py,sha256={name},1")
            hashes.append(package.zip_folder(self.tmp / name, self.tmp / f"{name}.zip"))
        self.assertEqual(hashes[0], hashes[1])

    def test_wrong_model_and_second_model_are_refused(self):
        base, _ = self.base("base")
        onnx, manifest = self.model("0" * 64)
        with self.assertRaises(package.PackageError):
            package.release(base, onnx, manifest, self.tmp / "bad.zip")
        onnx, manifest = self.model()
        package.release(base, onnx, manifest, self.tmp / "release.zip")
        with self.assertRaises(package.PackageError):
            package.release(self.tmp / "release.zip", onnx, manifest, self.tmp / "twice.zip")

    def test_content(self):
        base, _ = self.base("base")
        with zipfile.ZipFile(base) as archive:
            names = archive.namelist()
        self.assertEqual(names, sorted(package.CODE["model"]))
        self.assertFalse([n for n in names if any(x in n for x in ("label", "dgp", "oof"))])

    def test_rollback_package_holds_the_rollback_handler(self):
        package.stage("rollback", self.tmp / "rollback")
        package.zip_folder(self.tmp / "rollback", self.tmp / "rollback.zip")
        with zipfile.ZipFile(self.tmp / "rollback.zip") as archive:
            self.assertEqual(archive.namelist(), sorted(package.CODE["rollback"]))


if __name__ == "__main__":
    unittest.main()
