"""Entry point of the job `release` of model-release.yml (plan steps 8, 10, 13 to 15).

    python -m b17_release.jobs demo|release|drill|cleanup

Every input is an environment variable and its shape is checked:

    WORK_DIR           folder for downloads and the cleanup state, the same in all steps of the job
    BASE_PACKAGE       rl-ds-model.zip built from the same commit by tools/build_package.sh
    REGISTRY_BUCKET, RUNS_BUCKET
    GITHUB_REPOSITORY  owner/name, for `gh attestation verify`
    TRAIN_OUTPUT       output of the job train of the same run: {"artefacts": [sha]} or, for a drill,
                       {"silent": [4 sha], "good": [4 sha]}
    JOB_STARTED_AT     optional, set by the first step of the job: the time of the approval
    DRILL_SET, RESUME_FROM   drill only, optional, both or neither
    REBUILDS           drill only: the 5 results of the rebuild jobs as a JSON list

`cleanup` is the last step and runs after a failure or a cancel too; take new credentials first.
The drill takes new credentials before every run through tools/oidc_env.sh (ACCOUNT_ID in the env).
No package is built before its model has passed verify.verify_release.
"""
import importlib.util
import inspect
import json
import os
import re
import secrets
import subprocess
import sys
from pathlib import Path

from b17_data.canonical import dumps
from b17_rules import rules_sha256
from b17_rules.classes import CLASSES

from . import canary, drill, gate, inputs, package, predictions, release, verify
from .common import ALIAS_KEY, MODEL_ID, Clock, ReleaseError, parse_iso, sha256_hex

ROOT = Path(__file__).resolve().parents[1]
RUN_ID = re.compile(r"b17-\d{8}T\d{6}Z-[0-9a-f]{8}")
ROLE = "rl-ds-ci-release"
DEMO_REQUESTS = 10
STATE = "state.json"


def need(env, name, pattern=None):
    value = env.get(name, "")
    if not value or (pattern and not re.fullmatch(pattern, value)):
        raise ReleaseError(f"{name} is missing or has a wrong shape")
    return value


def new_run_id(clock):
    return f"b17-{clock.now().strftime('%Y%m%dT%H%M%SZ')}-{secrets.token_hex(4)}"


def train_output(env, keys, count):
    value = json.loads(need(env, "TRAIN_OUTPUT"))
    if not isinstance(value, dict) or set(value) != set(keys):
        raise ReleaseError(f"TRAIN_OUTPUT has exactly the fields {', '.join(keys)}")
    for key in keys:
        found = value[key]
        if (not isinstance(found, list) or len(found) != count
                or not all(inputs.is_sha(item) for item in found)):
            raise ReleaseError(f"TRAIN_OUTPUT.{key} is a list of {count} artefact hashes")
    return value


class Job:
    """What one run of the job needs. attested, load_model and fresh_deps are replaced in tests."""

    def __init__(self, env, fresh_deps, attested, root=ROOT, load_model=None, clock=None):
        self.env, self.fresh_deps, self.attested, self.root = env, fresh_deps, attested, Path(root)
        self.load_model, self.clock = load_model, clock or Clock()
        self.work = Path(need(env, "WORK_DIR"))
        self.work.mkdir(parents=True, exist_ok=True)
        self.bucket = need(env, "REGISTRY_BUCKET")
        self.verified = {}
        self.gh_log = []  # what gh said about each file, saved with a release

    def read_json(self, bucket, key):
        return json.loads(self.fresh_deps().store.get(bucket, key))

    def verify(self, deps, artefacts, taskset_sha256):
        for artefact in artefacts:
            found = inputs.fetch_verified(deps.store, self.bucket, artefact,
                                          self.work / "models", self.attested)
            if found[2].get("taskset_sha256") != taskset_sha256:
                raise ReleaseError("the model was trained on another task set")
            self.verified[artefact] = found

    def build(self, artefact, drill_run_id=None, variant=None):
        if artefact not in self.verified:
            raise ReleaseError("a package is built only from a verified model")
        model, manifest_path, _ = self.verified[artefact]
        target = self.work / "release.zip"
        package.release(Path(need(self.env, "BASE_PACKAGE")), model, manifest_path, target,
                        drill_run_id, variant)
        return target.read_bytes()

    def save_state(self, state):
        (self.work / STATE).write_text(json.dumps(state), encoding="utf-8")


def gh_attested(repo, log, runner=None):
    """attested(path) through verify.gh_verify; every answer of gh goes to `log`."""
    # The default is the runner gh_verify itself would use, so a replaced gh_verify keeps its gh.
    runner = runner or inspect.signature(verify.gh_verify).parameters["runner"].default
    def attested(path):
        def recording(command, **options):
            done = runner(command, **options)
            said = (getattr(done, "stdout", "") or "") + (getattr(done, "stderr", "") or "")
            log.append({"file": Path(path).name, "sha256": inputs.file_sha256(path),
                        "exit_code": done.returncode, "output": mask(said)})
            return done

        return verify.gh_verify(path, repo(), runner=recording)

    return attested


def save_evidence(job, deps, run_id, sha):
    """The manifest and what gh said about it and the model, to release-log/ (step 14)."""
    prefix = f"release-log/{run_id}/"
    release.put_once(deps, deps.runs_bucket, prefix + "manifest.json",
                     job.verified[sha][1].read_bytes())
    release.log_json(deps, run_id, "attestation-verify.json",
                     {"artefact_sha256": sha, "checks": job.gh_log})


def demo(job):
    sha = train_output(job.env, ("artefacts",), 1)["artefacts"][0]
    tasks = inputs.TaskFiles(job.root, "triage-stub")
    deps = job.fresh_deps()
    item = deps.registry.get(ALIAS_KEY)
    if item and item["version"] != release.FIRST_VERSION:
        raise ReleaseError("a release is live: the demo would replace it with the rules")
    job.verify(deps, [sha], tasks.sha256)
    release.check_size(job.build(sha))  # before anything is written
    run_id = new_run_id(job.clock)
    home = {"version": release.FIRST_VERSION, "artefact_sha256": rules_sha256(),
            "previous_version": None, "previous_artefact_sha256": None, "state": "live",
            "run_id": run_id, "alarm_at": None, "rolled_back_at": None}
    job.save_state({"mode": "demo", "prior": home, "done": False})
    record = release.demo(deps, run_id, sha, job.build, tasks.split("test") or tasks.tasks,
                          job.bucket)
    job.save_state({"mode": "demo", "prior": home, "done": True})
    return record


def frozen_inputs(job, plan, plan_hash):
    """Everything a release and a drill share, checked against the tagged plan."""
    found = inputs.TaskFiles(job.root, "triage-v1")
    if found.sha256 != plan["tasksets"]["triage-v1"]["taskset_sha256"]:
        raise ReleaseError("triage-v1 differs from the plan")
    golden_file = job.root / plan["golden"]["path"]
    if not golden_file.is_file() or inputs.file_sha256(golden_file) != plan["golden"]["sha256"]:
        raise ReleaseError("the golden list is missing or differs from the plan")
    ids = gate.read_golden_ids(golden_file)
    by_id = {task["task_id"]: task for task in found.split("calibration")}
    if len(ids) != plan["golden"]["n"] or not set(ids) <= set(by_id):
        raise ReleaseError("the golden list is not made of calibration tasks")
    replay_tasks = found.split("test")[:plan["canary"]["replay_requests"]]
    if len(replay_tasks) != plan["canary"]["replay_requests"]:
        raise ReleaseError("test has fewer tasks than the replay needs")
    return {"taskset": found, "golden_tasks": [by_id[i] for i in ids],
            "golden_labels": gate.read_golden_labels(found.labels_path, ids),
            "replay_tasks": replay_tasks,
            "replay_labels": gate.read_golden_labels(found.labels_path,
                                                     [t["task_id"] for t in replay_tasks]),
            "registry_bucket": job.bucket, "taskset_sha256": found.sha256,
            "plan_sha256": plan_hash}


def out_of_fold(job, deps, sha):
    """The out-of-fold file of a verified model, only with the hash its manifest names."""
    entry = next((f for f in job.verified[sha][2]["files"] if f["path"].startswith("oof-")), None)
    if entry is None:
        raise ReleaseError("the manifest names no out-of-fold file")
    data = deps.store.get(job.bucket, f"models/{MODEL_ID}/{sha}/{entry['path']}")
    if sha256_hex(data) != entry.get("sha256"):
        raise ReleaseError("the out-of-fold file differs from the verified manifest")
    return data


def normal_release(job, plan, plan_hash):
    sha = train_output(job.env, ("artefacts",), 1)["artefacts"][0]
    context = frozen_inputs(job, plan, plan_hash)
    # The hand-over runs after the promotion, so what it needs is checked here.
    context["llm_set"] = inputs.TaskFiles(job.root, "triage-llm-v1")
    for name, files in (("triage-v1", context["taskset"]), ("triage-llm-v1", context["llm_set"])):
        predictions.require_splits(name, files.split)
    started = job.env.get("JOB_STARTED_AT")
    deps = job.fresh_deps()
    job.verify(deps, [sha], context["taskset_sha256"])
    release.check_size(job.build(sha))  # before anything is written
    context["oof"] = out_of_fold(job, deps, sha)
    run_id = new_run_id(job.clock)
    prior = canary.preflight(deps)
    save_evidence(job, deps, run_id, sha)
    job.save_state({"mode": "release", "prior": prior, "done": False})
    record = release.release(
        deps, run_id, job.verified[sha][2], job.build, context["golden_tasks"],
        context["golden_labels"], context["replay_tasks"], context["replay_labels"], job.bucket,
        job.read_json, started=parse_iso(started) if started else None)
    job.save_state({"mode": "release", "prior": prior, "done": True})
    if record["outcome"] in ("promoted", "already_live"):
        hand_over(job, deps, run_id, sha, context)
    return record


def hand_over(job, deps, run_id, sha, context):
    """predictions-v1 and the out-of-fold file of the released model to release-log/ (step 14a)."""
    model_path = job.verified[sha][0]
    main_set, llm_set = context["taskset"], context["llm_set"]
    tasksets = {name: (files.sha256, {split: files.split(split) for split in splits})
                for (name, splits), files in zip(predictions.SPLITS.items(), (main_set, llm_set))}
    majority = inputs.majority_class([t["task_id"] for t in main_set.split("train")],
                                     main_set.labels_path, CLASSES)
    load = job.load_model
    if load is None:
        from b17_serve.model import load
    predict = load(model_path.read_bytes())
    lines = predictions.build(deps.registry, run_id, tasksets, majority,
                              lambda tasks: [predict(task) for task in tasks])
    release.put_once(deps, deps.runs_bucket, f"release-log/{run_id}/predictions-v1.jsonl",
                     predictions.to_ndjson(lines))
    release.put_once(deps, deps.runs_bucket, f"release-log/{run_id}/oof.jsonl", context["oof"])


def check_predictions(root, artefact):
    """After a drill alias#live must name the artefact that made predictions-v1 (B17-06)."""
    path = Path(root) / "handover" / "predictions-v1.ndjson"
    if not path.is_file():
        raise ReleaseError("handover/predictions-v1.ndjson is missing: commit it before the drill")
    with open(path, encoding="utf-8") as handle:
        found = {row["artefact_sha256"] for row in map(json.loads, handle)
                 if row["arm"] == "model"}
    if found != {artefact}:
        raise ReleaseError("predictions-v1 was made by another artefact than the released one")


def rebuilds(env):
    value = json.loads(need(env, "REBUILDS"))
    if (not isinstance(value, list) or len(value) != 5 or not all(
            isinstance(b, dict) and set(b) == {"canonical_sha256", "artefact_sha256", "cpu"}
            and inputs.is_sha(b["canonical_sha256"]) and inputs.is_sha(b["artefact_sha256"])
            and isinstance(b["cpu"], str) for b in value)):
        raise ReleaseError("REBUILDS is a list of 5 rebuild results")
    return value


def rollback_drill(job, plan, plan_hash):
    models = train_output(job.env, ("silent", "good"), 4)
    released = inputs.released(job.root)
    check_predictions(job.root, released["artefact_sha256"])
    built = rebuilds(job.env)
    drill_set = job.env.get("DRILL_SET", "")
    resume = job.env.get("RESUME_FROM", "")
    if drill_set or resume:
        # RESUME_FROM is not yet checked against the stored results: a run could be hidden or repeated.
        raise ReleaseError("resuming a drill is switched off; start a new drill")
    context = frozen_inputs(job, plan, plan_hash)
    deps = job.fresh_deps()
    job.verify(deps, [released["artefact_sha256"], *models["silent"], *models["good"]],
               context["taskset_sha256"])
    for artefact in job.verified:  # the largest form of each package, before the first change
        release.check_size(job.build(artefact, "dr-00000000T000000Z-00000000", "crash"))
    manifest = job.verified[released["artefact_sha256"]][2]
    context["p0"] = gate.choose_p0(manifest)[0]
    context["build"] = job.build
    context["unknown_service_tasks"] = drill.unlisted_service_tasks(
        context["replay_tasks"], plan["canary"]["unknown_service_requests"])
    run_id = new_run_id(job.clock)
    drill_set = drill_set or run_id
    runs = drill.schedule(drill_set, released["artefact_sha256"], models["silent"],
                          models["good"])
    release.log_json(deps, run_id, "drill.json", {"run_id": run_id, "drill_set": drill_set,
                                                  "resume_from": int(resume or 0)})
    release.log_json(deps, run_id, "rebuild.json",
                     {"builds": built, "summary": verify.rebuild_summary(built)})
    print(f"drill_set: {drill_set}")
    job.save_state({"mode": "drill", "prior": released, "run_id": run_id, "done": False})
    lines = drill.run_drill(job.fresh_deps, run_id, released, runs, context, int(resume or 0))
    job.save_state({"mode": "drill", "prior": released, "run_id": run_id, "done": True})
    return {"run_id": run_id, "drill_set": drill_set, "runs": len(lines)}


def cleanup(job):
    """After an unfinished run: no weights, live and alias#live as they were before it."""
    path = job.work / STATE
    if not path.is_file():
        return {"restored": False, "reason": "nothing was changed"}
    state = json.loads(path.read_text(encoding="utf-8"))
    if state["done"]:
        return {"restored": False, "reason": "the run finished"}
    deps = job.fresh_deps()
    current = deps.registry.get(ALIAS_KEY)
    if current is None:
        return {"restored": False, "reason": "alias#live was never written"}
    if state["mode"] == "drill":
        drill.check_released(deps, state["prior"])
        keys = ("version", "artefact_sha256", "previous_version", "previous_artefact_sha256")
        canary.point_to(deps, dict(current, **{k: state["prior"][k] for k in keys}),
                        {"state": "live", "run_id": state["run_id"], "alarm_at": None,
                         "rolled_back_at": None})
    else:
        canary.restore(deps, dict(current, **state["prior"]))
    return {"restored": True}


def take_credentials(env, runner=subprocess.run):
    """New OIDC credentials through the only file that touches the ID token."""
    script = ROOT.parent / "tools" / "oidc_env.sh"
    # The credentials path is the same on every call; the script also writes the account ID to GITHUB_ENV,
    # which must not land in a file that a job could upload.
    done = runner(["bash", str(script), ROLE], env=dict(env, GITHUB_ENV=os.devnull), timeout=120)
    if done.returncode != 0:
        raise ReleaseError("could not take new credentials")


def aws_deps(env, clock):
    import boto3

    from . import clients

    session = boto3.session.Session(region_name="eu-north-1")
    return canary.Deps(
        clients.Lambda(session.client("lambda")),
        clients.Registry(session.resource("dynamodb").Table("rl-ds-registry")),
        clients.Alarms(session.client("cloudwatch")), clients.Store(session.client("s3")),
        clock, need(env, "RUNS_BUCKET"))


def mask(text):
    """For the public log: tools/mask.py takes out whole ARNs and IDs, not only the account number."""
    spec = importlib.util.spec_from_file_location("b16_mask", ROOT.parent / "tools" / "mask.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.mask(text, os.environ.get("MASK_ACCOUNT_ID") or None)


def main(argv=None, env=os.environ):
    command = (sys.argv[1:] if argv is None else argv)
    if len(command) != 1 or command[0] not in ("demo", "release", "drill", "cleanup"):
        print("usage: python -m b17_release.jobs demo|release|drill|cleanup", file=sys.stderr)
        return 2
    command = command[0]
    try:
        clock = Clock()

        def fresh_deps():
            # The role session lasts at most an hour, a drill longer.
            if command == "drill":
                take_credentials(env)
            return aws_deps(env, clock)

        def repo():
            return need(env, "GITHUB_REPOSITORY", r"[\w.-]+/[\w.-]+")

        job = Job(env, fresh_deps, None)
        job.attested = gh_attested(repo, job.gh_log)
        if command == "demo":
            result = demo(job)
        elif command == "cleanup":
            result = cleanup(job)
        else:
            sys.path.append(str(ROOT / "plan"))
            import planfile

            plan = planfile.load_plan()
            found = planfile.problems(plan)
            if found:
                raise ReleaseError("; ".join(found))
            plan_hash = inputs.plan_of_tag(ROOT.parent, plan, planfile.plan_sha256)
            run = normal_release if command == "release" else rollback_drill
            result = run(job, plan, plan_hash)
        print(mask(dumps(result)))
        if command == "release" and result["outcome"] not in ("promoted", "already_live"):
            return 1
    except Exception as error:  # public logs: no traceback with ARNs
        print(mask(f"release job: {type(error).__name__}: {error}"), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
