"""What the jobs of model-release.yml read before they change anything."""
import hashlib
import json
import re
import subprocess
from pathlib import Path

from .common import MODEL_ID, ReleaseError, sha256_hex
from .verify import verify_release

PLAN_TAG = "plan-b17-v1"
PLAN_IN_REPO = "brief-17/plan/release-plan-v1.yaml"
RELEASED_FILE = "results/detail/b17-release.json"
RELEASED_KEYS = ("version", "package_sha256", "artefact_sha256", "previous_version",
                 "previous_artefact_sha256")
HEX64 = re.compile(r"[0-9a-f]{64}")


def is_sha(value):
    return isinstance(value, str) and HEX64.fullmatch(value) is not None


def plan_of_tag(repo_root, plan, plan_sha256, runner=subprocess.run):
    """The plan hash, only when the tag exists and holds the same plan."""
    done = runner(["git", "-C", str(repo_root), "show", f"{PLAN_TAG}:{PLAN_IN_REPO}"],
                  capture_output=True, timeout=60)
    if done.returncode != 0:
        raise ReleaseError(f"tag {PLAN_TAG} is missing")
    current = plan_sha256(plan)
    if plan_sha256(json.loads(done.stdout.decode("utf-8"))) != current:
        raise ReleaseError(f"the release plan differs from the one of tag {PLAN_TAG}")
    return current


def lock_entry(root, taskset_id):
    lock = json.loads((Path(root) / "config" / "tasksets.lock.json").read_text(encoding="utf-8"))
    if taskset_id not in lock:
        raise ReleaseError(f"{taskset_id} is not pinned in config/tasksets.lock.json")
    return lock[taskset_id]


class TaskFiles:
    """Task lines of a pinned set. Labels are not parsed here; labels.holdout is never opened."""

    def __init__(self, root, taskset_id):
        entry = lock_entry(root, taskset_id)
        self.path = Path(root) / entry["path"]
        sums = (self.path / "SHA256SUMS").read_bytes()
        self.sha256 = sha256_hex(sums)
        if self.sha256 != entry["taskset_sha256"]:
            raise ReleaseError(f"{taskset_id} differs from its lock entry")
        listed = {}
        for line in sums.decode("utf-8").splitlines():
            digest, _, name = line.partition(" ")
            listed[name.lstrip(" *")] = digest
        self.tasks = []
        for name in ("tasks.ndjson", "tasks.holdout.ndjson", "labels.ndjson"):
            if name not in listed:
                if name == "tasks.holdout.ndjson" and not (self.path / name).exists():
                    continue
                raise ReleaseError(f"{taskset_id}: {name} is not listed in SHA256SUMS")
            data = (self.path / name).read_bytes()
            if sha256_hex(data) != listed[name]:
                raise ReleaseError(f"{taskset_id}: changed file {name}")
            if name.startswith("tasks"):
                self.tasks += [json.loads(line) for line in data.decode("utf-8").split("\n")
                               if line.strip()]
        self.labels_path = self.path / "labels.ndjson"

    def split(self, name):
        return sorted((t for t in self.tasks if t["split"] == name), key=lambda t: t["task_id"])


def released(root):
    """The released version for a drill: the committed file, never an input of the run."""
    path = Path(root) / RELEASED_FILE
    if not path.is_file():
        raise ReleaseError(f"{RELEASED_FILE} is missing: there is no release to drill")
    record = json.loads(path.read_text(encoding="utf-8"))
    if record.get("outcome") != "promoted" or any(not record.get(k) for k in RELEASED_KEYS):
        raise ReleaseError(f"{RELEASED_FILE} does not describe a promoted release")
    return {key: record[key] for key in RELEASED_KEYS}


def fetch_verified(store, bucket, artefact_sha256, folder, attested):
    """Download one model and verify it. Returns (model path, manifest path, manifest).

    Every package is built from what this returns, so nothing unverified gets into a zip.
    """
    if not is_sha(artefact_sha256):
        raise ReleaseError("an artefact hash has 64 hex characters")
    folder = Path(folder) / artefact_sha256
    folder.mkdir(parents=True, exist_ok=True)
    prefix = f"models/{MODEL_ID}/{artefact_sha256}/"
    model, manifest_path = folder / "model.onnx", folder / "manifest.json"
    model.write_bytes(store.get(bucket, prefix + "model.onnx"))
    manifest_path.write_bytes(store.get(bucket, prefix + "manifest.json"))
    manifest = json.loads(manifest_path.read_bytes())
    attestation = manifest.get("attestation_sha256")
    if not is_sha(attestation):
        raise ReleaseError("the manifest names no attestation")
    bundle = folder / "attestation.jsonl"
    bundle.write_bytes(store.get(bucket, f"{prefix}attestation-model-{attestation}.jsonl"))
    verify_release(model, manifest_path, manifest, artefact_sha256, attested, bundle)
    return model, manifest_path, manifest


def majority_class(train_ids, labels_path, classes):
    """Most frequent observed label of train; a tie goes to the earlier class."""
    wanted = set(train_ids)
    counts = dict.fromkeys(classes, 0)
    with open(labels_path, encoding="utf-8") as handle:
        for line in handle:
            row = json.loads(line)
            if row["task_id"] in wanted:
                counts[row["label_observed"]] += 1
    return max(classes, key=counts.__getitem__)


def file_sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()
