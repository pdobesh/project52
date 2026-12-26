"""Entry points of the job release against fakes: demo, release, drill and cleanup."""
import io
import json
import sys
import zipfile
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]

import test_canary as fake  # noqa: E402
from b17_release import canary, clients, inputs, jobs, package  # noqa: E402
from b17_release.common import ALIAS_KEY, ReleaseError, sha256_hex  # noqa: E402

SHAS_DATA = {name: f"\x08model {name}".encode() for name in
             ["released"] + [f"silent{i}" for i in range(4)] + [f"good{i}" for i in range(4)]}
SHAS = {name: sha256_hex(data) for name, data in SHAS_DATA.items()}


class Lambda(fake.Lambda):
    """Reads what a real release zip holds."""

    def publish_version(self, function):
        version = str(len(self.code) + 1)
        self.code[version] = sha256_hex(self.pending)
        with zipfile.ZipFile(io.BytesIO(self.pending)) as archive:
            artefact = json.loads(archive.read("model/manifest.json"))["artefact_sha256"]
            drill = (json.loads(archive.read("drill/drill.json"))
                     if "drill/drill.json" in archive.namelist() else {})
        self.behaviour[version] = {"artefact": artefact, "crash": drill.get("variant") == "crash",
                                   "wrong": artefact in [SHAS[f"silent{i}"] for i in range(4)]}
        return version


class Store(fake.Store):
    def get(self, bucket, key):
        return self.objects[bucket, key]


def write_set(folder, splits):
    folder.mkdir(parents=True)
    signals = dict.fromkeys([f"x_{i:02d}" for i in range(1, 11)] + [f"f_{i:02d}" for i in range(1, 7)], 0.0)
    tasks = [{"task_id": f"{split[:2].encode().hex()}{i:012x}", "split": split, "service": "api", **signals}
             for split, n in splits.items() for i in range(n)]
    files = {"tasks.ndjson": "".join(json.dumps(t) + "\n" for t in tasks),
             "labels.ndjson": "".join(json.dumps(
                 {"task_id": t["task_id"], "label_observed": "crash_loop"}) + "\n" for t in tasks)}
    sums = ""
    for name, text in files.items():
        (folder / name).write_bytes(text.encode())
        sums += f"{sha256_hex(text.encode())}  {name}\n"
    (folder / "SHA256SUMS").write_bytes(sums.encode())
    return sha256_hex(sums.encode()), tasks


class World:
    def __init__(self, tmp_path, holdout=True):
        self.root = tmp_path / "brief"
        lock, sets = {}, {"triage-v1": {"train": 3, "calibration": 200, "test": 600, "holdout": 5},
                          "triage-stub": {"test": 12},
                          "triage-llm-v1": {"calibration": 2, "test": 2}}
        if not holdout:
            del sets["triage-v1"]["holdout"]
        for name, splits in sets.items():
            sha, tasks = write_set(self.root / "sets" / name, splits)
            lock[name] = {"path": f"sets/{name}", "taskset_sha256": sha}
            if name == "triage-v1":
                golden = [t["task_id"] for t in tasks if t["split"] == "calibration"]
        (self.root / "config").mkdir()
        (self.root / "config" / "tasksets.lock.json").write_text(json.dumps(lock))
        (self.root / "handover").mkdir()
        golden_file = self.root / "handover" / "golden-ids-v1.txt"
        golden_file.write_bytes("".join(i + "\n" for i in golden).encode())
        self.plan = {"tasksets": {n: {"taskset_sha256": e["taskset_sha256"]} for n, e in lock.items()},
                     "golden": {"path": "handover/golden-ids-v1.txt", "n": 200,
                                "sha256": inputs.file_sha256(golden_file)},
                     "canary": {"replay_requests": 600, "unknown_service_requests": 60}}
        self.deps = canary.Deps(Lambda(), fake.Registry(fake.item()), fake.Alarms(), Store(),
                                fake.Clock(), "runs")
        package.write_zip({"a.py": b"x"}, tmp_path / "base.zip")
        self.env = {"WORK_DIR": str(tmp_path / "work"), "REGISTRY_BUCKET": "reg",
                    "BASE_PACKAGE": str(tmp_path / "base.zip")}

    def put_model(self, name, stub=False):
        sha, data = SHAS[name], SHAS_DATA[name]
        lock = json.loads((self.root / "config" / "tasksets.lock.json").read_text())
        manifest = {"artefact_sha256": sha, "attestation_sha256": sha256_hex(b"bundle"),
                    "taskset_sha256": lock["triage-stub" if stub else "triage-v1"]["taskset_sha256"],
                    "metrics": {"oof_correct": 850, "oof_n": 1000},
                    "files": [{"path": "oof-1.ndjson", "sha256": sha256_hex(b"{}\n")}]}
        prefix = f"models/triage-clf/{sha}/"
        for key, value in (("model.onnx", data), ("manifest.json", json.dumps(manifest).encode()),
                           (f"attestation-model-{sha256_hex(b'bundle')}.jsonl", b"bundle"),
                           ("oof-1.ndjson", b"{}\n")):
            self.deps.store.objects["reg", prefix + key] = value
        return sha

    def job(self, **env):
        return jobs.Job(dict(self.env, **env), lambda: self.deps, lambda path: True, self.root,
                        load_model=lambda data: lambda task: [0, 0, 1, 0, 0, 0],
                        clock=self.deps.clock)


def output(**groups):
    return json.dumps(groups)


def logged(world, name):
    return [data for (bucket, key), data in world.deps.store.objects.items()
            if key.startswith("release-log/") and key.endswith("/" + name)]


def test_release_and_hand_over(tmp_path):
    world = World(tmp_path)
    sha = world.put_model("released")
    job = world.job(TRAIN_OUTPUT=output(artefacts=[sha]), JOB_STARTED_AT="2027-01-12T09:59:00Z")
    record = jobs.normal_release(job, world.plan, "e" * 64)
    assert record["outcome"] == "promoted" and record["approval_to_full_weight_s"] >= 60
    (predicted,) = logged(world, "predictions-v1.jsonl")
    assert len(predicted.splitlines()) == 3 * (200 + 600 + 5 + 4)
    assert logged(world, "oof.jsonl") == [b"{}\n"]
    assert logged(world, "manifest.json") == [world.deps.store.objects[
        "reg", f"models/triage-clf/{sha}/manifest.json"]]
    (saved,) = logged(world, "release.json")
    assert json.loads(saved)["evidence"] == f"ev:model:triage-clf@{sha[:16]}"
    # pull_results.py of Brief 16 takes every .ndjson for result lines.
    assert not [key for _, key in world.deps.store.objects
                if key.startswith("release-log/") and key.endswith(".ndjson")]
    assert jobs.cleanup(job)["restored"] is False
    assert world.deps.registry.get(ALIAS_KEY)["artefact_sha256"] == sha


@pytest.mark.parametrize("value", ["", "{}", '{"artefacts":["abc"]}',
                                   output(artefacts=["a" * 64, "b" * 64])])
def test_hashes_come_only_in_the_shape_of_the_train_output(tmp_path, value):
    with pytest.raises(ReleaseError):
        jobs.normal_release(World(tmp_path).job(TRAIN_OUTPUT=value), {}, "e" * 64)


def test_unverified_model_stops_before_any_change(tmp_path):
    world = World(tmp_path)
    sha = world.put_model("released")
    job = world.job(TRAIN_OUTPUT=output(artefacts=[sha]))
    job.attested = lambda path: False
    with pytest.raises(Exception, match="model_attestation"):
        jobs.normal_release(job, world.plan, "e" * 64)
    assert world.deps.lambda_.pending is None and not (job.work / jobs.STATE).exists()


def test_release_without_the_holdout_split_changes_nothing(tmp_path):
    world = World(tmp_path, holdout=False)
    sha = world.put_model("released")
    job = world.job(TRAIN_OUTPUT=output(artefacts=[sha]))
    before = dict(world.deps.store.objects)
    with pytest.raises(ReleaseError, match="holdout.*tasks.holdout.ndjson"):
        jobs.normal_release(job, world.plan, "e" * 64)
    assert world.deps.lambda_.pending is None and not (job.work / jobs.STATE).exists()
    assert world.deps.store.objects == before


def test_changed_out_of_fold_file_stops_before_any_change(tmp_path):
    world = World(tmp_path)
    sha = world.put_model("released")
    world.deps.store.objects["reg", f"models/triage-clf/{sha}/oof-1.ndjson"] = b"[]\n"
    job = world.job(TRAIN_OUTPUT=output(artefacts=[sha]))
    before = dict(world.deps.store.objects)
    with pytest.raises(ReleaseError, match="out-of-fold"):
        jobs.normal_release(job, world.plan, "e" * 64)
    assert world.deps.lambda_.pending is None and not (job.work / jobs.STATE).exists()
    assert world.deps.store.objects == before


def test_repeated_release_job_only_hands_over(tmp_path):
    world = World(tmp_path)
    sha = world.put_model("released")
    lam = world.deps.lambda_
    env = {"TRAIN_OUTPUT": output(artefacts=[sha])}
    assert jobs.normal_release(world.job(**env), world.plan, "e" * 64)["outcome"] == "promoted"
    live = lam.version
    lam.publish_version = lambda function: live  # what Lambda does for unchanged code
    world.deps.clock.sleep(1)
    record = jobs.normal_release(world.job(**env), world.plan, "e" * 64)
    assert record["outcome"] == "already_live"
    assert (lam.version, lam.weights) == (live, {})
    assert len(logged(world, "predictions-v1.jsonl")) == 2


def test_release_saves_what_gh_said(tmp_path):
    world = World(tmp_path)
    sha = world.put_model("released")
    job = world.job(TRAIN_OUTPUT=output(artefacts=[sha]))

    class Done:
        returncode, stdout, stderr = 0, "verified for account " + "1" * 12, ""

    job.attested = jobs.gh_attested(lambda: "owner/repo", job.gh_log, lambda command, **_: Done)
    jobs.normal_release(job, world.plan, "e" * 64)
    (saved,) = logged(world, "attestation-verify.json")
    checks = json.loads(saved)["checks"]
    assert [c["file"] for c in checks] == ["model.onnx", "manifest.json"]
    assert checks[0]["sha256"] == sha and checks[0]["exit_code"] == 0
    assert "verified" in checks[0]["output"] and "1" * 12 not in checks[0]["output"]


def test_registry_condition_uses_a_name_placeholder():
    calls = []

    class Table:
        def put_item(self, **args):
            calls.append(args)

    clients.Registry(Table()).put_alias({"model_id": "triage-clf", "revision": 3}, 2)
    assert calls[0]["ConditionExpression"] == "#r = :r"
    assert calls[0]["ExpressionAttributeNames"] == {"#r": "revision"}


def test_demo_ends_on_the_rules(tmp_path):
    world = World(tmp_path)
    sha = world.put_model("released", stub=True)
    record = jobs.demo(world.job(TRAIN_OUTPUT=output(artefacts=[sha])))
    assert record["answered"] == 10
    assert world.deps.lambda_.version == "1"
    assert world.deps.registry.get(ALIAS_KEY)["version"] == "1"


def test_demo_refuses_to_replace_a_release(tmp_path):
    world = World(tmp_path)
    sha = world.put_model("released", stub=True)
    world.deps.registry = fake.Registry(fake.item(version="7"))
    with pytest.raises(ReleaseError, match="live"):
        jobs.demo(world.job(TRAIN_OUTPUT=output(artefacts=[sha])))


def test_cleanup_after_a_dead_run(tmp_path):
    world = World(tmp_path)
    job = world.job()
    job.save_state({"mode": "release", "prior": fake.item(), "done": False})
    world.deps.lambda_.update_alias("f", "live", "1", {"2": 0.1})
    canary.write_item(world.deps, {"state": "canary"})
    assert jobs.cleanup(job) == {"restored": True}
    assert (world.deps.lambda_.version, world.deps.lambda_.weights) == ("1", {})
    assert world.deps.registry.get(ALIAS_KEY)["state"] == "live"


def predicted(world, artefact):
    (world.root / "handover" / "predictions-v1.ndjson").write_text(
        json.dumps({"arm": "model", "artefact_sha256": artefact}) + "\n")


def drill_world(tmp_path):
    world = World(tmp_path)
    for name in SHAS:
        world.put_model(name)
    lam = world.deps.lambda_
    lam.code["2"], lam.version = sha256_hex(b"released zip"), "2"
    lam.behaviour["2"] = {"artefact": SHAS["released"]}
    world.deps.registry = fake.Registry(fake.item(
        version="2", artefact_sha256=SHAS["released"], previous_version="1",
        previous_artefact_sha256=fake.OLD))
    detail = world.root / "results" / "detail"
    detail.mkdir(parents=True)
    (detail / "b17-release.json").write_text(json.dumps(
        {"outcome": "promoted", "version": "2", "package_sha256": lam.code["2"],
         "artefact_sha256": SHAS["released"], "previous_version": "1",
         "previous_artefact_sha256": fake.OLD}))
    predicted(world, SHAS["released"])
    build = {"canonical_sha256": "a" * 64, "artefact_sha256": "b" * 64, "cpu": "x"}
    env = {"TRAIN_OUTPUT": output(silent=[SHAS[f"silent{i}"] for i in range(4)],
                                  good=[SHAS[f"good{i}"] for i in range(4)]),
           "REBUILDS": json.dumps([build] * 5)}
    return world, env


def test_drill_uses_the_committed_release(tmp_path):
    world, env = drill_world(tmp_path)
    lam = world.deps.lambda_
    result = jobs.rollback_drill(world.job(**env), world.plan, "e" * 64)
    assert result["runs"] == 16
    assert (lam.version, lam.weights) == ("2", {})
    assert len(logged(world, "rebuild.json")) == 1


@pytest.mark.parametrize("change", [{"DRILL_SET": "b17-20270112T101500Z-1a2b3c4d"},
                                    {"DRILL_SET": "x", "RESUME_FROM": "3"}, {"REBUILDS": "[]"},
                                    {"DRILL_SET": "b17-20270112T101500Z-1a2b3c4d",
                                     "RESUME_FROM": "3"}])
def test_drill_checks_its_inputs(tmp_path, change):
    world, env = drill_world(tmp_path)
    with pytest.raises(ReleaseError):
        jobs.rollback_drill(world.job(**dict(env, **change)), world.plan, "e" * 64)


def test_drill_needs_the_committed_release(tmp_path):
    world, env = drill_world(tmp_path)
    (world.root / inputs.RELEASED_FILE).unlink()
    with pytest.raises(ReleaseError, match="no release"):
        jobs.rollback_drill(world.job(**env), world.plan, "e" * 64)


def test_drill_stops_without_the_predictions(tmp_path):
    world, env = drill_world(tmp_path)
    (world.root / "handover" / "predictions-v1.ndjson").unlink()
    with pytest.raises(ReleaseError, match="predictions-v1"):
        jobs.rollback_drill(world.job(**env), world.plan, "e" * 64)
    predicted(world, "f" * 64)
    with pytest.raises(ReleaseError, match="another artefact"):
        jobs.rollback_drill(world.job(**env), world.plan, "e" * 64)
    assert world.deps.lambda_.pending is None


def test_plan_tag(tmp_path):
    plan = {"a": 1}

    def git(code, text):
        class Done:
            returncode, stdout = code, text.encode()

        return lambda command, **_: Done

    def digest(value):
        return json.dumps(value, sort_keys=True)

    assert inputs.plan_of_tag(tmp_path, plan, digest, git(0, '{"a": 1}')) == digest(plan)
    for runner in (git(128, ""), git(0, '{"a": 2}')):
        with pytest.raises(ReleaseError):
            inputs.plan_of_tag(tmp_path, plan, digest, runner)


@pytest.mark.parametrize("command, stub", [("demo", True), ("release", False), ("drill", False)])
def test_a_too_large_package_stops_before_any_change(tmp_path, monkeypatch, command, stub):
    if command == "drill":
        world, env = drill_world(tmp_path)
    else:
        world = World(tmp_path)
        env = {"TRAIN_OUTPUT": output(artefacts=[world.put_model("released", stub=stub)])}
    monkeypatch.setattr(jobs.release, "MAX_DIRECT_ZIP", 10)
    job = world.job(**env)
    before = dict(world.deps.store.objects)
    with pytest.raises(ReleaseError, match="direct upload"):
        if command == "demo":
            jobs.demo(job)
        else:
            run = jobs.normal_release if command == "release" else jobs.rollback_drill
            run(job, world.plan, "e" * 64)
    assert world.deps.lambda_.pending is None and world.deps.store.objects == before
    assert not (job.work / jobs.STATE).exists()


def test_public_log_names_no_arn(monkeypatch):
    account = "1" * 12
    monkeypatch.setenv("MASK_ACCOUNT_ID", account)
    said = jobs.mask(f"User: arn:aws:sts::{account}:assumed-role/rl-ds-ci-release/gha-1-1 is not "
                     f"authorized; bucket rl-ds-runs-{account}-eu-north-1")
    assert "arn:" not in said and account not in said


def test_command_line_reports_a_missing_input(capsys):
    assert jobs.main(["demo"], {}) == 1
    assert "WORK_DIR" in capsys.readouterr().err
    assert jobs.main(["other"], {}) == 2
