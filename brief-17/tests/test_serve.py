import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from b17_data.canonical import sha256_hex  # noqa: E402
from b17_serve import handler as serve  # noqa: E402

SCHEMA = ROOT.parent / "brief-16" / "contracts" / "inference-log-v1.schema.json"
FIELDS = set(serve.NUMERIC) | {
    "request_id", "occurred_at", "source", "model_id", "artefact_sha256", "executed_version", "task_id",
    "service", "pred", "p_max", "fallback", "latency_ms", "synthetic"}
CONTEXT = SimpleNamespace(function_version="7", aws_request_id="inv-1")


def task(**changes):
    line = {name: 0.1 for name in serve.NUMERIC}
    line.update(x_03=3.5, task_id="50b94e51fabf4f25", service="api", summary="text")
    line.update(changes)
    return line


class Ssm:
    def __init__(self, value="true"):
        self.value, self.calls = value, 0

    def get_parameter(self, Name):
        self.calls += 1
        if isinstance(self.value, Exception):
            raise self.value
        return {"Parameter": {"Value": self.value}}


class S3:
    def __init__(self, error=None):
        self.error, self.puts = error, []

    def put_object(self, **arguments):
        if self.error:
            raise self.error
        self.puts.append(arguments)


class ServeTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.now = 0.0
        self.services = []

    def app(self, ssm=None, s3=None, model=b"onnx", digest=None, predict=None):
        if model is not None:
            (self.root / "model").mkdir(exist_ok=True)
            (self.root / "model" / "model.onnx").write_bytes(model)
            (self.root / "model" / "manifest.json").write_text(json.dumps(
                {"model_id": "triage-clf", "artefact_sha256": digest or sha256_hex(model)}))

        def default(line):
            self.services.append(line["service"])
            return [0.04, 0.03, 0.81, 0.07, 0.03, 0.02]

        return serve.App(root=self.root, ssm=ssm or Ssm(), s3=s3 or S3(), bucket="runs",
                         clock=lambda: self.now, loader=lambda data: predict or default)

    def run_app(self, app, **changes):
        return app.handle({"source": "replay", "tasks": [task(**changes)]}, CONTEXT)

    def assert_rules(self, app):
        row = self.run_app(app)["results"][0]
        self.assertTrue(row["fallback"])
        self.assertEqual(row["model_id"], "triage-rules-v1")
        self.assertEqual(row["artefact_sha256"], app.rules_sha)
        self.assertEqual(row["pred"], "crash_loop")
        self.assertIsNone(row["p_max"])

    def test_model_answers_and_log_matches_response(self):
        s3 = S3()
        response = self.run_app(self.app(s3=s3))
        row = response["results"][0]
        self.assertEqual((row["fallback"], row["model_id"], row["p_max"]), (False, "triage-clf", 0.81))
        self.assertEqual(response["executed_version"], "7")
        self.assertRegex(response["log_key"], r"^inference-log/dt=\d{4}-\d\d-\d\d/inv-1\.ndjson$")
        self.assertEqual(s3.puts[0]["IfNoneMatch"], "*")
        self.assertEqual([json.loads(x) for x in s3.puts[0]["Body"].decode().splitlines()], response["results"])
        self.assertEqual(set(row), FIELDS)
        self.assertRegex(row["request_id"], "^[0-9a-f]{16}$")

    def test_digest_mismatch(self):
        self.assert_rules(self.app(digest="0" * 64))

    def test_missing_model(self):
        self.assert_rules(self.app(model=None))

    def test_switch_not_true_or_unreadable(self):
        for value in ("false", "True", "", TimeoutError(), KeyError("x")):
            with self.subTest(value=value):
                self.assert_rules(self.app(ssm=Ssm(value)))

    def test_switch_cache_expires_and_old_value_is_not_reused(self):
        ssm = Ssm()
        app = self.app(ssm=ssm)
        self.assertFalse(self.run_app(app)["results"][0]["fallback"])
        ssm.value, self.now = TimeoutError(), 4.9
        self.assertFalse(self.run_app(app)["results"][0]["fallback"])
        self.assertEqual(ssm.calls, 1)
        self.now = 5.0
        self.assert_rules(app)
        self.assertEqual(ssm.calls, 2)

    def test_inference_error_is_an_invocation_error(self):
        def broken(line):
            raise RuntimeError("boom")

        with self.assertRaises(RuntimeError):
            self.run_app(self.app(predict=broken))

    def test_unknown_service_is_passed_to_the_model(self):
        row = self.run_app(self.app(), service="never-seen")["results"][0]
        self.assertFalse(row["fallback"])
        self.assertEqual(self.services, ["never-seen"])

    def test_request_ids_differ(self):
        app = self.app()
        ids = {self.run_app(app)["results"][0]["request_id"] for _ in range(2)}
        self.assertEqual(len(ids), 2)

    def test_failed_log_write(self):
        response = self.run_app(self.app(s3=S3(TimeoutError())))
        self.assertIsNone(response["log_key"])
        self.assertEqual(len(response["results"]), 1)

    def test_app_is_built_in_the_init_phase_of_lambda(self):
        code = (
            "import sys, types\n"
            "boto3, core, config = (types.ModuleType(n) for n in ('boto3', 'botocore', 'botocore.config'))\n"
            "made = []\n"
            "boto3.client = lambda name, config=None: made.append(name) or name\n"
            "config.Config = lambda **kw: None\n"
            "sys.modules.update({'boto3': boto3, 'botocore': core, 'botocore.config': config})\n"
            "sys.path.insert(0, sys.argv[1])\n"
            "from b17_serve import handler\n"
            "print(handler._app is not None, made)\n")
        done = subprocess.run([sys.executable, "-B", "-c", code, str(ROOT)], capture_output=True, text=True,
                              env=dict(os.environ, AWS_LAMBDA_FUNCTION_NAME="rl-ds-model"), check=False)
        self.assertEqual(done.stdout.strip(), "True ['ssm', 's3']", done.stderr)

    def test_bad_requests(self):
        app = self.app()
        missing = task()
        del missing["f_02"]
        for tasks in ([], [task()] * 101, [missing], [task(fault_class="crash_loop")], [task(x_01=True)],
                      [task(x_01=float("nan"))]):
            with self.assertRaises(ValueError):
                app.handle({"source": "replay", "tasks": tasks}, CONTEXT)
        for event in ({"source": "live", "tasks": [task()]}, {"source": "drill", "tasks": [task()], "n": 1}):
            with self.assertRaises(ValueError):
                app.handle(event, CONTEXT)

    def test_rows_against_schema(self):
        try:
            import jsonschema
        except ImportError:
            self.skipTest("jsonschema is not installed")
        if not SCHEMA.is_file():
            self.skipTest("the inference-log-v1 schema of Brief 16 is not in this checkout")
        schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
        for app in (self.app(), self.app(ssm=Ssm("false"))):
            jsonschema.validate(self.run_app(app)["results"][0], schema)


if __name__ == "__main__":
    unittest.main()
