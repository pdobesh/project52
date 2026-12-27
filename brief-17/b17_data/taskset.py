"""Load a frozen task set and verify its hashes before any line is used."""
import json
from dataclasses import dataclass
from pathlib import Path

from .canonical import sha256_hex

# Never opened here: holdout labels are read only through holdout scoring.
_NEVER_READ = "labels.holdout.ndjson"
# Calibration labels are read by the golden gate alone, and only for the golden IDs.
LABELLED_SPLITS = ("train", "test")


class TaskSetError(ValueError):
    pass


@dataclass(frozen=True)
class TaskSet:
    manifest: dict
    taskset_sha256: str
    tasks: list   # task lines of tasks.ndjson and, if present, tasks.holdout.ndjson
    labels: dict  # task_id -> label line of labels.ndjson, train and test tasks only


def _ndjson(data: bytes) -> list:
    return [json.loads(line) for line in data.decode("utf-8").split("\n") if line.strip()]


def load(path, lock_entry=None) -> TaskSet:
    """Return the task set in directory `path`.

    `lock_entry` is its entry in config/tasksets.lock.json; its `taskset_sha256`
    (and `taskset_id`, if given) must match. Without it only the set's own
    manifest is checked, which does not detect a consistently rebuilt set.
    """
    root = Path(path)
    sums = (root / "SHA256SUMS").read_bytes()
    digest = sha256_hex(sums)
    manifest = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
    if manifest.get("taskset_sha256") != digest:
        raise TaskSetError("SHA256SUMS does not match taskset_sha256 of the manifest")
    if lock_entry is not None:
        if lock_entry["taskset_sha256"] != digest:
            raise TaskSetError("taskset_sha256 does not match the lock entry")
        if lock_entry.get("taskset_id", manifest.get("taskset_id")) != manifest.get("taskset_id"):
            raise TaskSetError("taskset_id does not match the lock entry")

    files = {}
    for line in sums.decode("utf-8").splitlines():
        expected, _, name = line.partition(" ")
        name = name.lstrip(" *")
        if Path(name).name == _NEVER_READ:
            continue
        target = root / name
        if not target.resolve().is_relative_to(root.resolve()) or not target.is_file():
            raise TaskSetError(f"listed file is missing or outside the set: {name}")
        data = target.read_bytes()
        if sha256_hex(data) != expected:
            raise TaskSetError(f"changed file: {name}")
        files[name] = data

    for name in ("tasks.ndjson", "labels.ndjson", "dgp.yaml"):
        if name not in files:
            raise TaskSetError(f"not listed in SHA256SUMS: {name}")
    if (root / "tasks.holdout.ndjson").exists() and "tasks.holdout.ndjson" not in files:
        raise TaskSetError("not listed in SHA256SUMS: tasks.holdout.ndjson")

    tasks = _ndjson(files["tasks.ndjson"]) + _ndjson(files.get("tasks.holdout.ndjson", b""))
    wanted = {task["task_id"] for task in tasks if task["split"] in LABELLED_SPLITS}
    labels = {row["task_id"]: row for row in _ndjson(files["labels.ndjson"])
              if row["task_id"] in wanted}
    return TaskSet(manifest, digest, tasks, labels)
