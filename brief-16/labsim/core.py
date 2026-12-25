"""Seed rule, line writer, manifest writer and validator (ds-interfaces-v1.md, section 4)."""

import fnmatch
import hashlib
import json
import math
import re
from pathlib import Path

import numpy as np

from labsim import __version__

MANIFEST = "manifest.json"
SUMS = "SHA256SUMS"
HOLDOUT_LABELS = "labels.holdout.ndjson"
SCHEMA_PATH = Path(__file__).resolve().parents[1] / "contracts" / "labsim-taskset-v1.schema.json"

HEX16 = re.compile(r"[0-9a-f]{16}")
SIGNALS = tuple(f"x_{i:02d}" for i in range(1, 11))
FINGERPRINT = tuple(f"f_{i:02d}" for i in range(1, 7))
TASK_FIELDS = frozenset(
    ("task_id", "group_id", "variant_no", "split", "service", "ts", "summary") + SIGNALS + FINGERPRINT
)
LABEL_FIELDS = frozenset(
    ("task_id", "fault_class", "difficulty", "confuser_class", "ambiguous", "label_observed", "bayes_p")
)


# Seeds and IDs

def seed_for(root_seed, *path):
    key = "/".join([str(root_seed), *path]).encode()
    return int.from_bytes(hashlib.sha256(key).digest()[:8], "big")


def rng_for(root_seed, family, taskset_id, purpose, index):
    seed = seed_for(root_seed, family, taskset_id, purpose, str(index))
    return np.random.Generator(np.random.PCG64(seed))


def task_id(taskset_id, index):
    return hashlib.sha256(f"{taskset_id}/task/{index}".encode()).hexdigest()[:16]


def group_id(taskset_id, index):
    return hashlib.sha256(f"{taskset_id}/group/{index}".encode()).hexdigest()[:16]


# Lines and hashes

def _dump(value):
    if isinstance(value, np.generic):
        value = value.item()
    if value is None or isinstance(value, (bool, int)):
        return json.dumps(value)
    if isinstance(value, str):
        return json.dumps(value, ensure_ascii=False)
    if isinstance(value, float):
        if not math.isfinite(value):
            raise ValueError("a number that is not finite cannot be written")
        text = f"{value:.6f}"
        return "0.000000" if text == "-0.000000" else text
    if isinstance(value, (list, tuple)):
        return "[" + ",".join(_dump(v) for v in value) + "]"
    if isinstance(value, dict):
        if not all(isinstance(k, str) for k in value):
            raise TypeError("keys must be strings")
        return "{" + ",".join(f"{_dump(k)}:{_dump(value[k])}" for k in sorted(value)) + "}"
    raise TypeError(f"cannot write a value of type {type(value).__name__}")


def dumps_line(row):
    if not isinstance(row, dict):
        raise TypeError("a row must be a dict")
    return _dump(row)


def ndjson_bytes(rows):
    return "".join(dumps_line(row) + "\n" for row in rows).encode("utf-8")


def write_ndjson(path, rows):
    Path(path).write_bytes(ndjson_bytes(rows))


def read_ndjson(path):
    with open(path, encoding="utf-8", newline="\n") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def sha256_file(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


# Manifest

def _content_files(folder):
    names = [p.relative_to(folder).as_posix() for p in folder.rglob("*") if p.is_file()]
    return sorted(n for n in names if n not in (MANIFEST, SUMS))


def _rows(path):
    """Lines of an NDJSON file; 0 for any other file."""
    if path.suffix != ".ndjson":
        return 0
    with open(path, "rb") as handle:
        return sum(block.count(b"\n") for block in iter(lambda: handle.read(1 << 20), b""))


def write_manifest(folder, *, taskset_id, family, seed, splits, generator_commit, frozen_at,
                   holdout_labels_sha256=None):
    """Write SHA256SUMS and manifest.json for the files that are in the folder now."""
    folder = Path(folder)
    names = _content_files(folder)
    if any(Path(name).name == HOLDOUT_LABELS for name in names):
        raise ValueError("holdout labels must not lie in a task-set folder")
    files = [
        {"path": n, "sha256": sha256_file(folder / n), "bytes": (folder / n).stat().st_size,
         "rows": _rows(folder / n)}
        for n in names
    ]
    sums = "".join(f"{f['sha256']}  {f['path']}\n" for f in files)
    (folder / SUMS).write_bytes(sums.encode())
    manifest = {
        "schema": "labsim-taskset/v1",
        "taskset_id": taskset_id,
        "family": family,
        "labsim_version": __version__,
        "generator_commit": generator_commit,
        "seed": seed,
        "dgp_sha256": sha256_file(folder / "dgp.yaml"),
        "n_tasks": sum(splits.values()),
        "splits": dict(splits),
        "files": files,
        "taskset_sha256": sha256_file(folder / SUMS),
        "synthetic": True,
        "frozen_at": frozen_at,
    }
    if holdout_labels_sha256 is not None:
        manifest["holdout_labels_sha256"] = holdout_labels_sha256
    text = json.dumps(manifest, indent=2, sort_keys=True) + "\n"
    (folder / MANIFEST).write_bytes(text.encode())
    return manifest


# Validator

def _schema_errors(manifest):
    import jsonschema

    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    validator = jsonschema.Draft202012Validator(schema)
    return [f"{MANIFEST}: {e.json_path}: {e.message}" for e in validator.iter_errors(manifest)]


def _file_errors(folder, manifest, allow_missing):
    errors = []
    listed = {f["path"]: f for f in manifest["files"]}
    if len(listed) != len(manifest["files"]):
        errors.append(f"{MANIFEST}: a path is listed twice")
    present = set(_content_files(folder))
    for name in sorted(present - set(listed)):
        errors.append(f"{name}: not listed in the manifest")
    for name, entry in sorted(listed.items()):
        if name not in present:
            if not any(fnmatch.fnmatch(name, pattern) for pattern in allow_missing):
                errors.append(f"{name}: missing")
            continue
        path = folder / name
        if sha256_file(path) != entry["sha256"]:
            errors.append(f"{name}: SHA-256 differs from the manifest")
        if path.stat().st_size != entry["bytes"]:
            errors.append(f"{name}: size differs from the manifest")
        if _rows(path) != entry["rows"]:
            errors.append(f"{name}: number of rows differs from the manifest")
    if not (folder / SUMS).is_file():
        return errors + [f"{SUMS}: missing"]
    expected = "".join(f"{listed[n]['sha256']}  {n}\n" for n in sorted(listed))
    if (folder / SUMS).read_bytes() != expected.encode():
        errors.append(f"{SUMS}: differs from the files in the manifest")
    if sha256_file(folder / SUMS) != manifest["taskset_sha256"]:
        errors.append(f"{SUMS}: SHA-256 differs from taskset_sha256")
    if listed.get("dgp.yaml", {}).get("sha256") != manifest["dgp_sha256"]:
        errors.append("dgp.yaml: SHA-256 differs from dgp_sha256")
    return errors


def _row_errors(folder, manifest):
    """Rows of the task and label files. A family without tasks.ndjson has nothing to check here."""
    errors = []
    if not (folder / "tasks.ndjson").is_file():
        return errors
    tasks = read_ndjson(folder / "tasks.ndjson")
    holdout_path = folder / "tasks.holdout.ndjson"
    holdout = read_ndjson(holdout_path) if holdout_path.is_file() else []
    if any(t.get("split") == "holdout" for t in tasks):
        errors.append("tasks.ndjson: holds holdout rows")
    if any(t.get("split") != "holdout" for t in holdout):
        errors.append("tasks.holdout.ndjson: holds rows of another split")
    if bool(holdout) != ("holdout_labels_sha256" in manifest):
        errors.append(f"{MANIFEST}: holdout tasks and holdout_labels_sha256 must come together")

    ids = [t.get("task_id") for t in tasks + holdout]
    if any(not isinstance(i, str) or not HEX16.fullmatch(i) for i in ids):
        errors.append("tasks: a task_id is not 16 hex characters")
    if len(set(ids)) != len(ids):
        errors.append("tasks: a task_id is used twice")

    counts, split_of_group = {}, {}
    for t in tasks + holdout:
        counts[t.get("split")] = counts.get(t.get("split"), 0) + 1
        split_of_group.setdefault(t.get("group_id"), set()).add(t.get("split"))
    if counts != {k: v for k, v in manifest["splits"].items() if v}:
        errors.append("tasks: the split counts differ from the manifest")
    if any(len(s) > 1 for g, s in split_of_group.items() if g is not None):
        errors.append("tasks: a group is in more than one split")

    labels = read_ndjson(folder / "labels.ndjson") if (folder / "labels.ndjson").is_file() else None
    if labels is not None:
        label_ids = [row.get("task_id") for row in labels]
        if len(set(label_ids)) != len(label_ids):
            errors.append("labels.ndjson: a task_id is used twice")
        if set(label_ids) != {t.get("task_id") for t in tasks}:
            errors.append("labels.ndjson: the task_ids differ from tasks.ndjson")
    if manifest["family"] == "triage":
        if any(set(t) != TASK_FIELDS for t in tasks + holdout):
            errors.append("tasks: a row has other fields than the interface")
        if labels is None:
            errors.append("labels.ndjson: missing")
        elif any(set(row) != LABEL_FIELDS for row in labels):
            errors.append("labels.ndjson: a row has other fields than the interface")
    return errors


def validate_taskset(folder, allow_missing=()):
    """Return what is wrong with a task set; an empty list means valid.

    allow_missing holds name patterns of listed files that may be absent (rows of stream-v1).
    """
    folder = Path(folder)
    if not (folder / MANIFEST).is_file():
        return [f"{MANIFEST}: missing"]
    try:
        manifest = json.loads((folder / MANIFEST).read_text(encoding="utf-8"))
    except ValueError:
        return [f"{MANIFEST}: not JSON"]
    errors = _schema_errors(manifest)
    if errors:
        return errors
    errors = _file_errors(folder, manifest, allow_missing)
    try:
        return errors + _row_errors(folder, manifest)
    except (ValueError, AttributeError):
        return errors + ["a task or label file holds a line that is not a JSON object"]
