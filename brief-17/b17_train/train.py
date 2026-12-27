"""python -m b17_train.train --snapshot DIR --out DIR --git-commit HEX

Writes model.onnx, oof.ndjson and manifest.json (model-manifest/v1). The task set
is used only for taskset_sha256 and for the printed ceiling from bayes_p.
"""
import argparse
import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path

import b17_rules
from b17_data import taskset
from b17_data.canonical import dumps, sha256_hex
from b17_rules.classes import CLASSES

from . import features, gates, model
from .canonical_onnx import canonical_sha256

MODEL_ID = "triage-clf"
BRIEF_ROOT = Path(__file__).resolve().parent.parent
PLACEHOLDER = "attestation-placeholder.json"


def _ndjson(data: bytes) -> list:
    return [json.loads(line) for line in data.decode("utf-8").split("\n") if line.strip()]


def read_snapshot(snapshot_dir):
    """Return (manifest, rows by split); every listed file must match its hash."""
    root = Path(snapshot_dir)
    manifest = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
    splits = {}
    for entry in manifest["files"]:
        data = (root / entry["path"]).read_bytes()
        if sha256_hex(data) != entry["sha256"]:
            raise ValueError(f"snapshot file changed: {entry['path']}")
        splits[Path(entry["path"]).stem] = _ndjson(data)
    return manifest, splits


def find_taskset(rows, taskset_dir=None):
    """The given task set, or the one of config/tasksets.lock.json that holds all `rows`."""
    wanted = {row["task_id"] for row in rows}
    if taskset_dir:
        candidates = [(Path(taskset_dir), None)]
    else:
        lock = json.loads((BRIEF_ROOT / "config" / "tasksets.lock.json").read_text(encoding="utf-8"))
        candidates = [(BRIEF_ROOT / entry["path"], entry) for entry in lock.values()]
    for path, entry in candidates:
        if not (path / "manifest.json").is_file():
            continue
        data = taskset.load(path, entry)
        if wanted <= {task["task_id"] for task in data.tasks}:
            return data
    raise ValueError("no task set matches the snapshot")


def run(snapshot_dir, out_dir, git_commit, lock_path, taskset_dir=None, attestation=None,
        transform=None, variant=None) -> dict:
    """`transform` changes the train rows of a drill model; `variant` then enters the config hash."""
    if not re.fullmatch(r"[0-9a-f]{40}", git_commit):
        raise ValueError("--git-commit must be 40 hex characters")
    lock_sha256 = sha256_hex(Path(lock_path).read_bytes())
    snapshot, splits = read_snapshot(snapshot_dir)
    train, test = splits["train"], splits["test"]
    data = find_taskset(train + test, taskset_dir)
    if (transform is None) != (variant is None):
        raise ValueError("a changed train split needs a variant name, and only then")
    train = transform(train) if transform else train
    config = dict(model.train_config(), **({"variant": variant} if variant else {}))

    services = features.services_of(train)
    y = [CLASSES.index(row["label_observed"]) for row in train]
    estimator, chosen, oof = model.fit(features.matrix(train, services), y,
                                       [row["group_id"] for row in train])
    onnx_bytes = model.export(estimator, services)
    parity = gates.parity_check(*model.parity(estimator, onnx_bytes, test, services))

    oof_lines, oof_correct = [], 0
    for row, truth, (fold, p) in zip(train, y, oof):
        best = max(range(len(CLASSES)), key=p.__getitem__)
        oof_correct += best == truth
        oof_lines.append(dumps({"task_id": row["task_id"], "fold": fold, "pred": CLASSES[best],
                                "p": p, "p_max": p[best]}))
    oof_bytes = "".join(line + "\n" for line in oof_lines).encode("utf-8")
    rules_correct = sum(b17_rules.predict(row) == row["label_observed"] for row in train)

    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    (out / "model.onnx").write_bytes(onnx_bytes)
    (out / "oof.ndjson").write_bytes(oof_bytes)
    if attestation:
        bundle = Path(attestation).read_bytes()
    else:
        bundle = b'{"placeholder":"no attestation was made"}\n'
        (out / PLACEHOLDER).write_bytes(bundle)

    import onnx
    manifest = {
        "model_id": MODEL_ID,
        "artefact_sha256": sha256_hex(onnx_bytes),
        "canonical_sha256": canonical_sha256(onnx.load_model_from_string(onnx_bytes)),
        "format": "onnx",
        "files": [
            {"path": "model.onnx", "sha256": sha256_hex(onnx_bytes), "bytes": len(onnx_bytes)},
            {"path": f"oof-{sha256_hex(oof_bytes)}.ndjson", "sha256": sha256_hex(oof_bytes),
             "bytes": len(oof_bytes), "rows": len(oof_lines)},
        ],
        "git_commit": git_commit,
        "workflow_ref": os.environ.get("GITHUB_WORKFLOW_REF") or "local",
        "snapshot_id": snapshot["snapshot_id"],
        "taskset_sha256": data.taskset_sha256,
        "train_config_sha256": sha256_hex(dumps(config).encode("utf-8")),
        "lock_sha256": lock_sha256,
        "seeds": model.SEEDS,
        "metrics": {"oof_correct": int(oof_correct), "oof_n": len(train),
                    "rules_correct": int(rules_correct), "rules_n": len(train)},
        "parity": parity,
        "attestation_sha256": sha256_hex(bundle),
        "created_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    (out / "manifest.json").write_bytes((dumps(manifest) + "\n").encode("utf-8"))
    gates.require_no_pickle(out, BRIEF_ROOT)

    n = len(train)
    ceiling = sum(data.labels[row["task_id"]]["bayes_p"] for row in test)
    print(f"model: {chosen['kind']} {chosen['params']}")
    print(f"artefact_sha256: {manifest['artefact_sha256']}")
    print(f"canonical_sha256: {manifest['canonical_sha256']}")
    print(f"p0 (out of fold): {oof_correct} of {n}; rules: {rules_correct} of {n}")
    print(f"ceiling from bayes_p on test: {ceiling:.1f} of {len(test)} expected correct")
    return manifest


def main(argv=None) -> None:
    parser = argparse.ArgumentParser(prog="python -m b17_train.train")
    parser.add_argument("--snapshot", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--git-commit", required=True)
    parser.add_argument("--taskset", help="default: found through config/tasksets.lock.json")
    parser.add_argument("--lock", default=str(BRIEF_ROOT / "requirements.txt"),
                        help="hashed requirements file of the training job")
    parser.add_argument("--attestation", help="attestation bundle of model.onnx")
    args = parser.parse_args(argv)
    run(args.snapshot, args.out, args.git_commit, args.lock, args.taskset, args.attestation)


if __name__ == "__main__":
    main()
