"""Generate the two Brief 17 stub task sets (ds-interfaces-v1.md, sections 4 and 5).

Standard library only, because numpy is not installed: every generator is
``random.Random(seed_for(...))``. ``seed_for`` is exactly the seed rule of the
interfaces, but the drawn values are NOT those of numpy's PCG64, so the numpy
check value (first standard normal 0.623733) cannot be reproduced here.
Numbers from a stub are not results. The recorded responses in triage-llm-stub
are hand-made stand-ins; their shape is a proposal until a probe fixture exists.

``generator_commit`` and ``frozen_at`` come from the arguments or, on a
rebuild, from the stored manifest.
"""

import argparse
import hashlib
import json
import random
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT_SEED = 20270101
FAMILY = "triage"
LABSIM_VERSION = "stub-0"
CLASSES = ("cpu_saturation", "memory_leak", "crash_loop", "error_burst",
           "latency_regression", "queue_lag")
PRIORS = (0.30, 0.22, 0.18, 0.14, 0.10, 0.06)
SERVICES = ("api", "auth", "billing", "search", "worker")
TOOL_NAME = "report_fault_class"
BRIEF_DIR = Path(__file__).resolve().parent.parent

# id -> (splits as (name, number of groups), variants per group)
TASKSETS = {
    "triage-stub": ((("train", 9), ("calibration", 3), ("test", 3)), 4),
    "triage-llm-stub": ((("development", 8), ("calibration", 4), ("test", 8)), 1),
}


def seed_for(root_seed: int, *path: str) -> int:
    key = "/".join([str(root_seed), *path]).encode()
    return int.from_bytes(hashlib.sha256(key).digest()[:8], "big")


def _rounded(value):
    if isinstance(value, float):
        return round(value, 6) + 0.0  # + 0.0 turns -0.0 into 0.0
    if isinstance(value, dict):
        return {k: _rounded(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_rounded(v) for v in value]
    return value


def canonical(obj) -> str:
    return json.dumps(_rounded(obj), sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def _ndjson(rows) -> bytes:
    return "".join(canonical(r) + "\n" for r in rows).encode()


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _short_id(taskset_id: str, kind: str, index: int) -> str:
    return _sha(f"{taskset_id}/{kind}/{index}".encode())[:16]


def _dgp() -> bytes:
    """JSON text, which is also valid YAML and readable without a YAML library."""
    dgp = {"classes": list(CLASSES), "priors": list(PRIORS), "services": list(SERVICES),
           "class_assignment": "group index modulo 6 (priors are not used in the stub)",
           "prototype": "x_01..x_06: 3.0 at the index of the class, else 0.0; x_07..x_10: noise",
           "mix": "(1 - difficulty/2) * class + difficulty/2 * confuser",
           "difficulty": "Beta(2,2)", "group_noise_sd": 0.4, "variant_noise_sd": 0.05,
           "ambiguous_rate": 0.05, "label_noise": 0.0, "bayes_p": "1 - difficulty/2"}
    return (json.dumps(dgp, sort_keys=True, indent=1) + "\n").encode()


def build_tasks(taskset_id: str):
    splits, variants = TASKSETS[taskset_id]
    names = [name for name, n in splits for _ in range(n)]
    start = datetime(2027, 1, 4, 8, 0, tzinfo=timezone.utc)
    tasks, labels = [], []
    for g, split in enumerate(names):
        rng = random.Random(seed_for(ROOT_SEED, FAMILY, taskset_id, "group", str(g)))
        cls = g % len(CLASSES)
        confuser = (cls + 1 + rng.randrange(len(CLASSES) - 1)) % len(CLASSES)
        difficulty = rng.betavariate(2.0, 2.0)
        ambiguous = rng.random() < 0.05
        service = rng.choice(SERVICES)
        mix = difficulty / 2
        x_base = [(3.0 * ((i == cls) * (1 - mix) + (i == confuser) * mix) if i < 6 else 0.0)
                  + rng.gauss(0.0, 0.4) for i in range(10)]
        f_base = [rng.gauss(0.0, 1.0) for _ in range(6)]
        minutes = rng.randrange(5, 40)
        for v in range(variants):
            index = g * variants + v
            task_id = _short_id(taskset_id, "task", index)
            ts = start + timedelta(minutes=25 * index)
            task = {"task_id": task_id, "group_id": _short_id(taskset_id, "group", g),
                    "variant_no": v + 1, "split": split, "service": service,
                    "ts": ts.strftime("%Y-%m-%dT%H:%M:%SZ"),
                    "summary": f"{service}: signals away from baseline for {minutes + v} minutes"}
            task.update({f"x_{i + 1:02d}": b + rng.gauss(0.0, 0.05) for i, b in enumerate(x_base)})
            task.update({f"f_{i + 1:02d}": b + rng.gauss(0.0, 0.05) for i, b in enumerate(f_base)})
            tasks.append(task)
            labels.append({"task_id": task_id, "fault_class": CLASSES[cls], "difficulty": difficulty,
                           "confuser_class": CLASSES[confuser], "ambiguous": ambiguous,
                           "label_observed": CLASSES[cls], "bayes_p": 1 - mix})
    return tasks, labels


def build_responses(tasks, labels) -> list:
    """Recorded mock answers: development 1 trial, test 3 trials (8 and 24 calls).

    Test tasks 0 to 4 are, in order: correct, wrong, a class outside the enum,
    no tool call, correct in 2 of 3 trials. All other answers are correct.
    """
    truth = {lab["task_id"]: lab["fault_class"] for lab in labels}
    rows = []
    for split, trials in (("development", 1), ("test", 3)):
        for n, task in enumerate(t for t in tasks if t["split"] == split):
            right = truth[task["task_id"]]
            wrong = CLASSES[(CLASSES.index(right) + 1) % len(CLASSES)]
            for trial in range(1, trials + 1):
                answer = right
                case = n if split == "test" else None
                if case == 1 or (case == 4 and trial == 3):
                    answer = wrong
                elif case == 2:
                    answer = "disk_full"
                if case == 3:
                    content, stop = [{"text": "no tool call"}], "end_turn"
                else:
                    content = [{"toolUse": {"toolUseId": f"stub-{task['task_id']}-{trial}",
                                            "name": TOOL_NAME, "input": {"fault_class": answer}}}]
                    stop = "tool_use"
                rows.append({"task_id": task["task_id"], "trial_no": trial, "response": {
                    "output": {"message": {"role": "assistant", "content": content}},
                    "stopReason": stop, "usage": {"inputTokens": 400, "outputTokens": 40}}})
    return rows


def build_taskset(taskset_id: str, generator_commit: str, frozen_at: str) -> dict:
    """Return {file name: bytes} for one task set."""
    tasks, labels = build_tasks(taskset_id)
    files = {"dgp.yaml": _dgp(), "labels.ndjson": _ndjson(labels), "tasks.ndjson": _ndjson(tasks)}
    if taskset_id == "triage-llm-stub":
        files["responses.ndjson"] = _ndjson(build_responses(tasks, labels))
    sums = "".join(f"{_sha(files[p])}  {p}\n" for p in sorted(files)).encode()
    splits, variants = TASKSETS[taskset_id]
    manifest = {
        "schema": "labsim-taskset/v1", "taskset_id": taskset_id, "family": FAMILY,
        "labsim_version": LABSIM_VERSION, "generator_commit": generator_commit, "seed": ROOT_SEED,
        "dgp_sha256": _sha(files["dgp.yaml"]), "n_tasks": len(tasks),
        "splits": {name: n * variants for name, n in splits},
        "files": [{"path": p, "sha256": _sha(files[p]), "bytes": len(files[p]),
                   "rows": files[p].count(b"\n") if p.endswith(".ndjson") else 0}
                  for p in sorted(files)],
        "taskset_sha256": _sha(sums), "synthetic": True, "frozen_at": frozen_at,
    }
    files["SHA256SUMS"] = sums
    files["manifest.json"] = (canonical(manifest) + "\n").encode()
    return files


def main(argv=None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--generator-commit", help="40 hex characters")
    parser.add_argument("--frozen-at", help="UTC time ending in Z")
    parser.add_argument("--out", type=Path, default=BRIEF_DIR / "tests" / "fixtures")
    parser.add_argument("--lock", type=Path, default=BRIEF_DIR / "config" / "tasksets.lock.json")
    args = parser.parse_args(argv)

    lock = json.loads(args.lock.read_text(encoding="utf-8")) if args.lock.exists() else {}
    for taskset_id in TASKSETS:
        target = args.out / taskset_id
        stored_path = target / "manifest.json"
        stored = json.loads(stored_path.read_text(encoding="utf-8")) if stored_path.exists() else {}
        commit = args.generator_commit or stored.get("generator_commit")
        frozen_at = args.frozen_at or stored.get("frozen_at")
        if not commit or not re.fullmatch(r"[0-9a-f]{40}", commit):
            parser.error("--generator-commit (40 hex) is required for a first build")
        if not frozen_at or not frozen_at.endswith("Z"):
            parser.error("--frozen-at (UTC, ending in Z) is required for a first build")
        files = build_taskset(taskset_id, commit, frozen_at)
        target.mkdir(parents=True, exist_ok=True)
        for name, data in files.items():
            (target / name).write_bytes(data)
        lock[taskset_id] = {"path": f"tests/fixtures/{taskset_id}",
                            "taskset_sha256": _sha(files["SHA256SUMS"])}
    args.lock.parent.mkdir(parents=True, exist_ok=True)
    args.lock.write_bytes((canonical(lock) + "\n").encode())


if __name__ == "__main__":
    main()
