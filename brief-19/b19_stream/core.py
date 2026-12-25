"""Seed rule, IDs, line writer, manifest writer and validator (ds-interfaces-v1.md, section 4).

Own copy until Brief 16 hands over `labsim.core`.
"""

import fnmatch
import hashlib
import json
import math
import re
from pathlib import Path

import numpy as np

from b19_stream import LABSIM_VERSION

MANIFEST = "manifest.json"
SUMS = "SHA256SUMS"
HEX40 = re.compile(r"[0-9a-f]{40}")


def seed_for(root_seed, *path):
    key = "/".join([str(root_seed), *path]).encode()
    return int.from_bytes(hashlib.sha256(key).digest()[:8], "big")


def rng_for(root_seed, family, taskset_id, purpose, index):
    seed = seed_for(root_seed, family, taskset_id, purpose, str(index))
    return np.random.Generator(np.random.PCG64(seed))


def task_id(taskset_id, n):
    return hashlib.sha256(f"{taskset_id}/task/{n}".encode()).hexdigest()[:16]


def group_id(taskset_id, n):
    return hashlib.sha256(f"{taskset_id}/group/{n}".encode()).hexdigest()[:16]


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


def dumps_line(obj):
    """Canonical line: sorted keys, floats with 6 decimals, no negative zero, LF."""
    if not isinstance(obj, dict):
        raise TypeError("a row must be a dict")
    return (_dump(obj) + "\n").encode("utf-8")


def ndjson_bytes(rows):
    return b"".join(dumps_line(row) for row in rows)


def read_ndjson(path):
    with open(path, encoding="utf-8", newline="\n") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def sha256_file(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def count_rows(path):
    """Lines of an NDJSON file; 0 for any other file."""
    if Path(path).suffix != ".ndjson":
        return 0
    with open(path, "rb") as handle:
        return sum(block.count(b"\n") for block in iter(lambda: handle.read(1 << 20), b""))


def content_files(folder):
    folder = Path(folder)
    names = [p.relative_to(folder).as_posix() for p in folder.rglob("*") if p.is_file()]
    return sorted((n for n in names if n not in (MANIFEST, SUMS)), key=str.encode)


def file_entry(folder, name):
    path = Path(folder) / name
    return {"path": name, "sha256": sha256_file(path), "bytes": path.stat().st_size, "rows": count_rows(path)}


def sums_bytes(files):
    ordered = sorted(files, key=lambda f: f["path"].encode())
    return "".join(f"{f['sha256']}  {f['path']}\n" for f in ordered).encode()


def manifest_bytes(manifest):
    return (json.dumps(manifest, indent=2, sort_keys=True) + "\n").encode()


def write_manifest(folder, *, taskset_id, family, seed, splits, generator_commit, frozen_at, files=None):
    """Write SHA256SUMS and manifest.json. `files` avoids hashing large files a second time."""
    folder = Path(folder)
    if not HEX40.fullmatch(generator_commit):
        raise ValueError("generator_commit must be 40 hex characters")
    if not frozen_at.endswith("Z"):
        raise ValueError("frozen_at must be a UTC time ending with Z")
    if files is None:
        files = [file_entry(folder, name) for name in content_files(folder)]
    files = sorted(files, key=lambda f: f["path"].encode())
    (folder / SUMS).write_bytes(sums_bytes(files))
    manifest = {
        "schema": "labsim-taskset/v1",
        "taskset_id": taskset_id,
        "family": family,
        "labsim_version": LABSIM_VERSION,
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
    (folder / MANIFEST).write_bytes(manifest_bytes(manifest))
    return manifest


def validate_taskset(folder, allow_missing=()):
    """Errors of a set folder against its own manifest; an empty list means it is consistent."""
    folder = Path(folder)
    required = ("schema", "taskset_id", "family", "labsim_version", "generator_commit", "seed",
                "dgp_sha256", "n_tasks", "splits", "files", "taskset_sha256", "synthetic", "frozen_at")
    try:
        manifest = json.loads((folder / MANIFEST).read_bytes())
        missing = [k for k in required if k not in manifest]
        listed = {f["path"]: f for f in manifest.get("files", [])}
    except (OSError, ValueError, KeyError, TypeError):
        return [f"{MANIFEST}: missing or unreadable"]
    errors = [f"{MANIFEST}: field {k} is missing" for k in missing]
    if errors:
        return errors
    if manifest["synthetic"] is not True:
        errors.append(f"{MANIFEST}: synthetic is not true")
    if sum(manifest["splits"].values()) != manifest["n_tasks"]:
        errors.append(f"{MANIFEST}: splits do not add up to n_tasks")
    if len(listed) != len(manifest["files"]):
        errors.append(f"{MANIFEST}: a path is listed twice")
    present = set(content_files(folder))
    errors += [f"{name}: not listed in the manifest" for name in sorted(present - set(listed))]
    for name, entry in sorted(listed.items()):
        if name not in present:
            if not any(fnmatch.fnmatch(name, pattern) for pattern in allow_missing):
                errors.append(f"{name}: missing")
            continue
        actual = file_entry(folder, name)
        for key in ("sha256", "bytes", "rows"):
            if actual[key] != entry[key]:
                errors.append(f"{name}: {key} differs from the manifest")
    if not (folder / SUMS).is_file():
        return errors + [f"{SUMS}: missing"]
    if (folder / SUMS).read_bytes() != sums_bytes(manifest["files"]):
        errors.append(f"{SUMS}: differs from the files in the manifest")
    if sha256_file(folder / SUMS) != manifest["taskset_sha256"]:
        errors.append(f"{SUMS}: SHA-256 differs from taskset_sha256")
    if listed.get("dgp.yaml", {}).get("sha256") != manifest["dgp_sha256"]:
        errors.append("dgp.yaml: SHA-256 differs from dgp_sha256")
    return errors
