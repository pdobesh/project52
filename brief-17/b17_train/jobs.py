"""Entry point of the jobs `train` and `rebuild` of model-release.yml (plan steps 5, 8, 15, 16).

    python -m b17_train.jobs train     snapshot and models into WORK_DIR
        (the workflow attests WORK_DIR/models/*/model.onnx: one bundle)
    python -m b17_train.jobs seal      MODEL_BUNDLE: its hash goes into every manifest
        (the workflow attests WORK_DIR/models/*/manifest.json: one bundle)
    python -m b17_train.jobs publish   MODEL_BUNDLE, MANIFEST_BUNDLE, REGISTRY_BUCKET
    python -m b17_train.jobs rebuild   snapshot and one model, no AWS

Environment: MODE (demo, release or drill), WORK_DIR, GITHUB_SHA; GITHUB_OUTPUT and GITHUB_STEP_SUMMARY
when set. demo trains on the stub. release and drill need the tagged plan. A drill trains only the
8 drill models: 4 with shuffled labels and 4 good ones, each on 95 % of the groups.
"""
import hashlib
import json
import os
import platform
import random
import re
import sys
from pathlib import Path

from b17_data import snapshot
from b17_release import inputs
from b17_release.common import ReleaseError
from b17_release.drill import seed_for

from . import publish, train

ROOT = Path(__file__).resolve().parents[1]
MODES = ("demo", "release", "drill")
TABLE = "rl-ds-registry"
DRILL_GROUPS = {"silent": 4, "good": 4}


def shuffled_labels(index):
    """Train rows whose observed labels are dealt out again among the same rows."""
    def transform(rows):
        labels = [row["label_observed"] for row in rows]
        random.Random(seed_for(20270101, "release", "drill-model", "labels", str(index))).shuffle(labels)
        return [dict(row, label_observed=label) for row, label in zip(rows, labels)]
    return transform


def group_subset(index):
    """Train rows of 95 % of the groups (rounded down)."""
    def transform(rows):
        def rank(group):
            key = f"{seed_for(20270101, 'release', 'drill-model', 'groups', str(index))}/{group}"
            return hashlib.sha256(key.encode()).hexdigest()

        groups = sorted({row["group_id"] for row in rows}, key=rank)
        kept = set(groups[:len(groups) * 95 // 100])
        return [row for row in rows if row["group_id"] in kept]
    return transform


def model_specs(mode):
    """(output group, transform, variant) of every model the job trains."""
    if mode != "drill":
        return [("artefacts", None, None)]
    return ([("silent", shuffled_labels(i), f"labels-{i}") for i in range(DRILL_GROUPS["silent"])]
            + [("good", group_subset(i), f"groups-{i}") for i in range(DRILL_GROUPS["good"])])


def _need(env, name):
    if not env.get(name):
        raise ReleaseError(f"{name} is not set")
    return env[name]


def _append(env, name, text):
    if env.get(name):
        with open(env[name], "a", encoding="utf-8", newline="\n") as handle:
            handle.write(text)


def check_frozen(mode, root=ROOT):
    """release and drill stop without the tag or when the plan or the task set differs."""
    if mode == "demo":
        return
    sys.path.append(str(root / "plan"))
    import planfile

    plan = planfile.load_plan()
    taskset_dir = root / inputs.lock_entry(root, "triage-v1")["path"]
    found = planfile.problems(plan, taskset_dir, "triage-v1", root)
    if found:
        raise ReleaseError("; ".join(found))
    inputs.plan_of_tag(root.parent, plan, planfile.plan_sha256)


def train_models(env, specs, work, root=ROOT, run=train.run):
    """Snapshot of the mode's task set, then one folder per model. Returns [(group, folder, manifest)]."""
    mode = _need(env, "MODE")
    commit = _need(env, "GITHUB_SHA")
    name = "triage-stub" if mode == "demo" else "triage-v1"
    entry = inputs.lock_entry(root, name)
    taskset_dir = root / entry["path"]
    snapshot.build(taskset_dir, work / "snapshot", commit, entry)
    found = []
    for index, (group, transform, variant) in enumerate(specs):
        folder = work / "models" / f"m{index}"  # names no kind of model
        manifest = run(work / "snapshot", folder, commit, root / "requirements.txt", taskset_dir,
                       transform=transform, variant=variant)
        found.append((group, folder, manifest))
    return found


def cmd_train(env, work, root=ROOT, run=train.run):
    mode = _need(env, "MODE")
    if mode not in MODES:
        raise ReleaseError("MODE is demo, release or drill")
    check_frozen(mode, root)
    models = train_models(env, model_specs(mode), work, root, run)
    listing = [{"group": group, "folder": folder.name} for group, folder, _ in models]
    (work / "train.json").write_text(json.dumps(listing), encoding="utf-8")
    for _, _, manifest in models:
        metrics = manifest["metrics"]
        _append(env, "GITHUB_STEP_SUMMARY",
                f"- `{manifest['artefact_sha256']}`: p0 {metrics['oof_correct']} of {metrics['oof_n']}, "
                f"rules {metrics['rules_correct']} of {metrics['rules_n']}\n")


def _listing(work):
    return json.loads((work / "train.json").read_text(encoding="utf-8"))


def cmd_seal(env, work):
    for entry in _listing(work):
        publish.set_attestation(work / "models" / entry["folder"], _need(env, "MODEL_BUNDLE"))


def cmd_publish(env, work, s3, dynamodb):
    """Returns the job output: the artefact hashes by group."""
    bucket = _need(env, "REGISTRY_BUCKET")
    bundles = _need(env, "MODEL_BUNDLE"), _need(env, "MANIFEST_BUNDLE")
    publish.publish_snapshot(work / "snapshot", s3, bucket)
    output = {}
    for entry in _listing(work):
        item = publish.publish_model(work / "models" / entry["folder"], *bundles, s3, dynamodb,
                                     bucket, TABLE)
        output.setdefault(entry["group"], []).append(item["artefact_sha256"])
    every = [sha for shas in output.values() for sha in shas]
    if len(set(every)) != len(every):
        raise ReleaseError("two models are the same artefact")
    line = json.dumps(output, sort_keys=True, separators=(",", ":"))
    _append(env, "GITHUB_OUTPUT", f"train_output={line}\n")
    print(line)
    return output


def cpu_name(cpuinfo=Path("/proc/cpuinfo")):
    try:
        found = re.search(r"^model name\s*:\s*(.+)$", cpuinfo.read_text(encoding="utf-8"), re.M)
    except OSError:
        found = None
    return found.group(1).strip() if found else platform.machine()


def cmd_rebuild(env, work, root=ROOT, run=train.run):
    check_frozen("drill", root)
    manifest = train_models(dict(env, MODE="drill"), [("artefacts", None, None)], work, root,
                            run)[0][2]
    result = {"canonical_sha256": manifest["canonical_sha256"],
              "artefact_sha256": manifest["artefact_sha256"], "cpu": cpu_name()}
    line = json.dumps(result, sort_keys=True, separators=(",", ":"))
    _append(env, "GITHUB_OUTPUT", f"rebuild={line}\n")
    print(line)
    return result


def main(argv=None, env=os.environ):
    command = sys.argv[1:] if argv is None else argv
    if len(command) != 1 or command[0] not in ("train", "seal", "publish", "rebuild"):
        print("usage: python -m b17_train.jobs train|seal|publish|rebuild", file=sys.stderr)
        return 2
    command = command[0]
    try:
        work = Path(_need(env, "WORK_DIR"))
        work.mkdir(parents=True, exist_ok=True)
        if command == "train":
            cmd_train(env, work)
        elif command == "seal":
            cmd_seal(env, work)
        elif command == "rebuild":
            cmd_rebuild(env, work)
        else:
            import boto3

            cmd_publish(env, work, boto3.client("s3", region_name="eu-north-1"),
                        boto3.client("dynamodb", region_name="eu-north-1"))
    except Exception as error:  # public logs: no traceback with ARNs
        from b17_release.jobs import mask

        print(mask(f"train job: {type(error).__name__}: {error}"), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
