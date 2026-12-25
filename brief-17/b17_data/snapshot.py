"""Build a data-snapshot/v1 from a task set: one NDJSON file per split and a manifest."""
from collections import defaultdict
from pathlib import Path

from . import taskset
from .canonical import dumps, sha256_hex

LABELLED_SPLITS = ("train", "test")
TASK_FIELDS = frozenset(
    ["task_id", "group_id", "variant_no", "split", "service", "ts", "summary"]
    + [f"x_{i:02d}" for i in range(1, 11)]
    + [f"f_{i:02d}" for i in range(1, 7)])


class SnapshotError(ValueError):
    pass


def _json_type(value) -> str:
    if isinstance(value, str):
        return "string"
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        # variant_no is the only integer field; a measurement of exactly 0 stays a number.
        return "number"
    raise SnapshotError(f"unexpected value type: {type(value).__name__}")


def build(taskset_dir, out_dir, git_commit, lock_entry=None) -> dict:
    """Write the split files, then manifest.json, to `out_dir`; return the manifest."""
    data = taskset.load(taskset_dir, lock_entry)
    splits = defaultdict(list)
    group_splits = defaultdict(set)
    types = {}
    seen = set()
    for task in data.tasks:
        if set(task) != TASK_FIELDS:
            raise SnapshotError(f"task line fields differ: {sorted(set(task) ^ TASK_FIELDS)}")
        if task["task_id"] in seen:
            raise SnapshotError("duplicate task_id")
        seen.add(task["task_id"])
        split = task["split"]
        if split not in data.manifest["splits"]:
            raise SnapshotError(f"split not in the task-set manifest: {split}")
        group_splits[task["group_id"]].add(split)
        row = dict(task)
        if split in LABELLED_SPLITS:
            label = data.labels.get(task["task_id"])
            if label is None:
                raise SnapshotError(f"no label line for a {split} task")
            row["label_observed"] = label["label_observed"]
        for key, value in row.items():
            types[key] = "integer" if key == "variant_no" else _json_type(value)
        splits[split].append(row)

    group_overlap = sum(1 for names in group_splits.values() if len(names) > 1)
    if group_overlap:
        raise SnapshotError(f"group_overlap is {group_overlap}, must be 0")
    counts = {name: len(rows) for name, rows in splits.items()}
    if counts != {name: n for name, n in data.manifest["splits"].items() if n}:
        raise SnapshotError("split counts differ from the task-set manifest")

    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    files, row_hashes = [], []
    for split in sorted(splits):
        lines = [dumps(row) for row in sorted(splits[split], key=lambda r: r["task_id"])]
        row_hashes += [sha256_hex(line.encode("utf-8")) for line in lines]
        content = "".join(line + "\n" for line in lines).encode("utf-8")
        (out / f"{split}.ndjson").write_bytes(content)
        files.append({"path": f"{split}.ndjson", "sha256": sha256_hex(content),
                      "bytes": len(content), "rows": len(lines)})

    row_hash_sorted = sha256_hex("\n".join(sorted(row_hashes)).encode("utf-8"))
    manifest = {
        "snapshot_id": row_hash_sorted[:16],
        "source": "files",
        "files": files,
        "rows": len(row_hashes),
        "row_hash_sorted": row_hash_sorted,
        "schema_sha256": sha256_hex(dumps(types).encode("utf-8")),
        "split_counts": counts,
        "group_overlap": group_overlap,
        "git_commit": git_commit,
        "synthetic": data.manifest["synthetic"],
    }
    (out / "manifest.json").write_bytes((dumps(manifest) + "\n").encode("utf-8"))
    return manifest
