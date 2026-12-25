"""Rehearsal of the demo mode: train, seal, publish, demo, clean-up and rollback through the real entry
points, with one S3, DynamoDB, Lambda and SSM in memory behind a stand-in boto3. Each published version runs
the code of its own zip, built by b17_release/package.py. The attestation bundles and `gh` are fakes. The base
package holds no wheels: numpy and onnxruntime come from the test environment.
"""
import base64
import copy
import importlib
import io
import json
import subprocess
import sys
import zipfile
from decimal import Decimal
from functools import partial
from pathlib import Path
from types import ModuleType, SimpleNamespace

import pytest

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]

import test_canary as fake  # noqa: E402
from b17_data.canonical import sha256_hex  # noqa: E402
from b17_release import jobs as release_jobs  # noqa: E402
from b17_release import package, verify  # noqa: E402
from b17_rules import rules_sha256  # noqa: E402
from b17_train import jobs as train_jobs  # noqa: E402
from test_train import ApiError  # noqa: E402

for needed in ("numpy", "sklearn", "skl2onnx", "onnx", "onnxruntime", "jsonschema"):
    pytest.importorskip(needed)

ROOT = HERE.parent
PACKAGED = ("b17_serve", "b17_rules", "b17_data", "b17_rollback")
REPO = "owner/project52"
SWITCH = "/rl/ds/model/enabled"


def schema_check(name, value):
    import jsonschema

    schema = json.loads((ROOT / "contracts" / name).read_text(encoding="utf-8"))
    jsonschema.validate(value, schema)


def from_zip(data, folder, module):
    """Import `module` from the unpacked zip only, not from the checkout."""
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        archive.extractall(folder)

    def ours():
        return [name for name in sys.modules if name.split(".")[0] in PACKAGED]

    saved = {name: sys.modules.pop(name) for name in ours()}
    sys.path.insert(0, str(folder))
    importlib.invalidate_caches()
    try:
        found = importlib.import_module(module)
        for name in ours():
            assert Path(sys.modules[name].__file__).is_relative_to(folder), name
        return found
    finally:
        sys.path.remove(str(folder))
        for name in ours():
            del sys.modules[name]
        sys.modules.update(saved)


class Cloud:
    """The one state that every step reads and writes."""

    def __init__(self, folder, first_package):
        self.folder = folder
        self.objects = {}  # (bucket, key) -> bytes
        self.items = {}  # (model_id, item_id) -> plain dict
        self.parameters = {SWITCH: "true"}
        self.codes = {"1": first_package}
        self.latest = first_package
        self.alias = {"version": "1", "weights": {}, "revision": 0}
        self.apps = {}
        self.on_invoke = None
        self.invocations = 0

    # S3
    def put_object(self, Bucket, Key, Body, IfNoneMatch=None):
        if IfNoneMatch == "*" and (Bucket, Key) in self.objects:
            raise ApiError("PreconditionFailed")
        self.objects[Bucket, Key] = bytes(Body)

    def get_object(self, Bucket, Key):
        if (Bucket, Key) not in self.objects:
            raise ApiError("NoSuchKey")
        return {"Body": io.BytesIO(self.objects[Bucket, Key])}

    # SSM
    def get_parameter(self, Name):
        return {"Parameter": {"Value": self.parameters[Name]}}

    # DynamoDB, the low-level client
    def put_item(self, TableName, Item, ConditionExpression):
        assert TableName == "rl-ds-registry" and ConditionExpression == "attribute_not_exists(model_id)"
        item = {name: next(iter(value.values())) for name, value in Item.items()}
        key = item["model_id"], item["item_id"]
        if key in self.items:
            raise ApiError("ConditionalCheckFailedException")
        self.items[key] = item

    def get_item(self, TableName, Key, ConsistentRead):
        item = self.items.get((Key["model_id"]["S"], Key["item_id"]["S"]))
        if item is None:
            return {}

        def typed(value):
            if value is None:
                return {"NULL": True}
            return {"N": str(value)} if isinstance(value, int) else {"S": value}

        return {"Item": {name: typed(value) for name, value in item.items()}}

    def update_item(self, TableName, Key, UpdateExpression, ConditionExpression,
                    ExpressionAttributeNames, ExpressionAttributeValues):
        item = self.items[Key["model_id"]["S"], Key["item_id"]["S"]]
        if str(item["revision"]) != ExpressionAttributeValues[":seen"]["N"]:
            raise ApiError("ConditionalCheckFailedException")
        for placeholder, name in ExpressionAttributeNames.items():
            (kind, value), = ExpressionAttributeValues[":" + placeholder[1:]].items()
            item[name] = int(value) if kind == "N" else value

    # Lambda
    def get_alias(self, FunctionName, Name):
        assert (FunctionName, Name) == ("rl-ds-model", "live")
        found = {"FunctionVersion": self.alias["version"], "RevisionId": str(self.alias["revision"])}
        if self.alias["weights"]:
            found["RoutingConfig"] = {"AdditionalVersionWeights": dict(self.alias["weights"])}
        return found

    def update_alias(self, FunctionName, Name, FunctionVersion, RoutingConfig, RevisionId=None):
        if RevisionId is not None and RevisionId != str(self.alias["revision"]):
            raise ApiError("PreconditionFailedException")
        assert FunctionVersion in self.codes
        self.alias = {"version": FunctionVersion, "revision": self.alias["revision"] + 1,
                      "weights": dict(RoutingConfig["AdditionalVersionWeights"])}
        return {"RevisionId": str(self.alias["revision"])}

    def update_function_code(self, FunctionName, ZipFile):
        self.latest = ZipFile

    def get_waiter(self, name):
        return SimpleNamespace(wait=lambda **_: None)

    def publish_version(self, FunctionName):
        last = str(len(self.codes))
        if self.codes[last] != self.latest:  # Lambda publishes nothing for unchanged code
            last = str(len(self.codes) + 1)
            self.codes[last] = self.latest
        return {"Version": last}

    def get_function_configuration(self, FunctionName, Qualifier):
        digest = bytes.fromhex(sha256_hex(self.codes[Qualifier]))
        return {"CodeSha256": base64.b64encode(digest).decode()}

    def invoke(self, FunctionName, Qualifier, Payload):
        if self.on_invoke:
            hook, self.on_invoke = self.on_invoke, None
            hook()
        version = self.alias["version"] if Qualifier == "live" else Qualifier
        if version not in self.apps:
            module = from_zip(self.codes[version], self.folder / f"v{version}", "b17_serve.handler")
            module._app = module.App(ssm=self, s3=self)
            self.apps[version] = module
        self.invocations += 1
        context = SimpleNamespace(function_version=version, aws_request_id=f"inv-{self.invocations}")
        try:
            body = self.apps[version].handler(json.loads(Payload), context)
        except Exception as error:
            return {"FunctionError": "Unhandled", "Payload": io.BytesIO(repr(error).encode())}
        return {"Payload": io.BytesIO(json.dumps(body).encode())}


class Table:
    """DynamoDB, the resource interface of b17_release.clients.Registry: numbers come back as Decimal."""

    def __init__(self, cloud):
        self.cloud = cloud

    def get_item(self, Key, ConsistentRead):
        item = self.cloud.items.get((Key["model_id"], Key["item_id"]))
        if item is None:
            return {}
        return {"Item": {name: Decimal(v) if isinstance(v, int) else v for name, v in item.items()}}

    def put_item(self, Item, ConditionExpression, ExpressionAttributeNames=None,
                 ExpressionAttributeValues=None):
        key = Item["model_id"], Item["item_id"]
        current = self.cloud.items.get(key)
        if ConditionExpression == "attribute_not_exists(model_id)":
            allowed = current is None
        else:
            assert (ConditionExpression, ExpressionAttributeNames) == ("#r = :r", {"#r": "revision"})
            allowed = current is not None and current["revision"] == ExpressionAttributeValues[":r"]
        if not allowed:
            raise ApiError("ConditionalCheckFailedException")
        self.cloud.items[key] = copy.deepcopy(Item)


class Rehearsal:
    def __init__(self, tmp_path, monkeypatch):
        self.tmp = tmp_path
        package.stage("model", tmp_path / "stage-model")
        package.zip_folder(tmp_path / "stage-model", tmp_path / "rl-ds-model.zip")
        self.cloud = Cloud(tmp_path / "lambda", (tmp_path / "rl-ds-model.zip").read_bytes())
        self.clock = fake.Clock()
        self.attested = set()  # subject digests of the fake attestations

        boto3 = ModuleType("boto3")
        boto3.client = lambda service, **_: self.cloud
        resource = SimpleNamespace(Table=lambda name: Table(self.cloud))
        boto3.session = SimpleNamespace(Session=lambda **_: SimpleNamespace(
            client=boto3.client, resource=lambda service: resource))
        monkeypatch.setitem(sys.modules, "boto3", boto3)
        monkeypatch.setattr(release_jobs, "Clock", lambda: self.clock)
        monkeypatch.setattr(verify, "gh_verify", partial(verify.gh_verify, runner=self.gh))
        monkeypatch.setenv("RUNS_BUCKET", "runs")
        monkeypatch.setenv("ENABLED_PARAMETER", SWITCH)
        monkeypatch.delenv("AWS_LAMBDA_FUNCTION_NAME", raising=False)
        self.monkeypatch = monkeypatch

    def gh(self, command, **_):
        assert command[:3] == ["gh", "attestation", "verify"] and command[command.index("-R") + 1] == REPO
        found = sha256_hex(Path(command[3]).read_bytes()) in self.attested
        return subprocess.CompletedProcess(command, 0 if found else 1, "",
                                           "" if found else "no attestations found")

    def attest(self, name, work, filename):
        """What actions/attest does: one bundle for all subjects."""
        subjects = sorted(sha256_hex(p.read_bytes()) for p in work.glob(f"models/*/{filename}"))
        assert subjects
        self.attested.update(subjects)
        bundle = self.tmp / f"{name}.jsonl"
        bundle.write_bytes(json.dumps({"bundle": name, "subjects": subjects}).encode() + b"\n")
        return str(bundle)

    def train(self):
        """The job train. Returns its output as the workflow hands it to the job release."""
        work, out = self.tmp / "train-work", self.tmp / "train-output.txt"
        env = {"MODE": "demo", "GITHUB_SHA": "c" * 40, "WORK_DIR": str(work),
               "REGISTRY_BUCKET": "reg", "GITHUB_OUTPUT": str(out)}
        assert train_jobs.main(["train"], env) == 0
        env["MODEL_BUNDLE"] = self.attest("model", work, "model.onnx")
        assert train_jobs.main(["seal"], env) == 0
        env["MANIFEST_BUNDLE"] = self.attest("manifest", work, "manifest.json")
        assert train_jobs.main(["publish"], env) == 0
        name, _, value = out.read_text(encoding="utf-8").strip().partition("=")
        assert name == "train_output"
        return value

    def release_env(self, train_output):
        return {"WORK_DIR": str(self.tmp / "release-work"), "REGISTRY_BUCKET": "reg",
                "RUNS_BUCKET": "runs", "BASE_PACKAGE": str(self.tmp / "rl-ds-model.zip"),
                "GITHUB_REPOSITORY": REPO, "TRAIN_OUTPUT": train_output,
                "JOB_STARTED_AT": "2027-01-12T09:59:00Z"}

    def alias_item(self):
        item = self.cloud.items["triage-clf", "alias#live"]
        schema_check("registry-item-v1.schema.json",
                     {k: v for k, v in item.items() if k != "item_id"})
        return item

    def records(self, name):
        return [data for (bucket, key), data in self.cloud.objects.items()
                if bucket == "runs" and key.startswith("release-log/") and key.endswith("/" + name)]


@pytest.fixture(scope="module")
def trained(tmp_path_factory):
    """Training is the slow step: once, then every test starts from a copy of the same state."""
    from threadpoolctl import threadpool_limits

    patch = pytest.MonkeyPatch()
    try:
        world = Rehearsal(tmp_path_factory.mktemp("train"), patch)
        # Many fits on 36 rows: more OpenMP threads than one only make it slower.
        with threadpool_limits(limits=1):
            output = world.train()
    finally:
        patch.undo()
    return output, world.cloud.objects, world.cloud.items, world.attested


@pytest.fixture
def rehearsal(tmp_path, monkeypatch, trained):
    output, objects, items, attested = trained
    world = Rehearsal(tmp_path, monkeypatch)
    world.cloud.objects, world.cloud.items = dict(objects), copy.deepcopy(items)
    world.attested, world.output = set(attested), output
    return world


def test_train_output_is_what_the_release_job_reads(rehearsal):
    (sha,) = json.loads(rehearsal.output)["artefacts"]
    cloud = rehearsal.cloud
    item = cloud.items["triage-clf", f"version#{sha}"]
    schema_check("registry-item-v1.schema.json", {k: v for k, v in item.items() if k != "item_id"})
    manifest = json.loads(cloud.objects["reg", item["manifest_key"]])
    schema_check("model-manifest-v1.schema.json", manifest)
    assert sha256_hex(cloud.objects["reg", f"models/triage-clf/{sha}/model.onnx"]) == sha
    assert any(key.startswith("snapshots/") for _, key in cloud.objects)


def test_demo_then_cleanup_then_demo_again(rehearsal, capsys):
    env, cloud = rehearsal.release_env(rehearsal.output), rehearsal.cloud
    (sha,) = json.loads(rehearsal.output)["artefacts"]
    assert release_jobs.main(["demo"], env) == 0, capsys.readouterr().err

    (record,) = map(json.loads, rehearsal.records("release.json"))
    assert (record["version"], record["answered"], record["errors"]) == ("2", 10, 0)
    assert cloud.objects["reg", f"releases/triage-clf/{record['package_sha256']}/package.zip"] \
        == cloud.codes["2"]
    rows = [json.loads(line) for line in rehearsal.records("inference-log.jsonl")[0].splitlines()]
    assert {(r["executed_version"], r["artefact_sha256"], r["fallback"]) for r in rows} == {("2", sha, False)}
    logs = [data for (bucket, key), data in cloud.objects.items()
            if bucket == "runs" and key.startswith("inference-log/")]
    assert len(logs) == 10

    item = rehearsal.alias_item()
    assert (cloud.alias["version"], cloud.alias["weights"]) == ("1", {})
    assert (item["version"], item["artefact_sha256"], item["state"]) == ("1", rules_sha256(), "live")

    before = copy.deepcopy(item), dict(cloud.alias)
    assert release_jobs.main(["cleanup"], env) == 0
    assert (rehearsal.alias_item(), cloud.alias) == before

    rehearsal.clock.sleep(60)
    assert release_jobs.main(["demo"], env) == 0, capsys.readouterr().err
    assert sorted(cloud.codes) == ["1", "2"] and cloud.alias["version"] == "1"


def test_switch_off_fails_the_demo_and_leaves_the_rules(rehearsal, capsys):
    rehearsal.cloud.parameters[SWITCH] = "false"
    assert release_jobs.main(["demo"], rehearsal.release_env(rehearsal.output)) == 1
    assert "not all answered" in capsys.readouterr().err
    assert rehearsal.cloud.alias["version"] == "1"
    assert rehearsal.alias_item()["version"] == "1"


def test_unattested_manifest_stops_the_demo_before_any_change(rehearsal, capsys):
    (sha,) = json.loads(rehearsal.output)["artefacts"]
    key = "reg", f"models/triage-clf/{sha}/manifest.json"
    rehearsal.cloud.objects[key] += b"\n"
    assert release_jobs.main(["demo"], rehearsal.release_env(rehearsal.output)) == 1
    assert "manifest_attestation" in capsys.readouterr().err
    assert list(rehearsal.cloud.codes) == ["1"]
    assert ("triage-clf", "alias#live") not in rehearsal.cloud.items


def test_rollback_function_reads_the_item_of_the_demo(rehearsal, capsys):
    """An alarm at the first request: the packaged rollback handler moves live back to version 1."""
    package.stage("rollback", rehearsal.tmp / "stage-rollback")
    package.zip_folder(rehearsal.tmp / "stage-rollback", rehearsal.tmp / "rollback.zip")
    module = from_zip((rehearsal.tmp / "rollback.zip").read_bytes(), rehearsal.tmp / "rollback-fn",
                      "b17_rollback.handler")
    for name, value in (("MODEL_FUNCTION_NAME", "rl-ds-model"), ("MODEL_ALIAS", "live"),
                        ("REGISTRY_TABLE", "rl-ds-registry"), ("MODEL_ID", "triage-clf")):
        rehearsal.monkeypatch.setenv(name, value)  # brief-17/infra/17-serve/main.tf
    seen = []

    def alarm():
        rehearsal.clock.sleep(1)
        at = rehearsal.clock.now().isoformat()
        event = {"time": at, "detail": {"alarmName": "rl-ds-model-errors",
                                        "state": {"value": "ALARM", "timestamp": at}}}
        seen.append((module.handler(event, None), rehearsal.alias_item().copy(),
                     rehearsal.cloud.alias["version"]))

    rehearsal.cloud.on_invoke = alarm
    env = rehearsal.release_env(rehearsal.output)
    assert release_jobs.main(["demo"], env) == 1
    assert "not all answered" in capsys.readouterr().err
    ((report, item, version),) = seen
    assert (report["rollback"], version) == ("moved_to_previous", "1")
    assert (item["state"], item["version"], item["artefact_sha256"]) == ("rolled_back", "1", rules_sha256())
    assert release_jobs.main(["cleanup"], env) == 0
    assert rehearsal.cloud.alias["version"] == "1" and rehearsal.alias_item()["state"] == "live"
