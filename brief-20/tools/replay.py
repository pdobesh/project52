"""Replay of the committed scripts (acceptance check of ``ci/offline.sh``).

    python tools/replay.py record --set DIR --mutants FILE [--out FILE]
    python tools/replay.py check  --set DIR [--recorded FILE] [--jobs 4]

``record`` runs every reference, naive script and counted mutant of a set once and writes
``results/detail/recorded-scripts.ndjson``. ``check`` runs them again and prints "reproduced N of M";
exit 1 when N < M. Equal means equal ``result_vars`` after rounding, with no tolerance. Only committed
scripts run: the local backend refuses anything else, so a program of the agent cannot be here.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tools")]

RECORDED = ROOT / "results" / "detail" / "recorded-scripts.ndjson"


def programs() -> dict[str, tuple[Path, str]]:
    """code_sha256 -> (file, family) of every committed program of a family."""
    found = {}
    for pattern in ("traps/*/reference.py", "traps/*/naive.py", "mutants/*/*.py"):
        for path in sorted(ROOT.glob(pattern)):
            found[hashlib.sha256(path.read_bytes()).hexdigest()] = (path, path.parent.name)
    return found


def jobs_by_task(set_folder: Path) -> dict[str, dict]:
    from b20_traps import mutate

    return {j["task"]["task_id"]: j for j in mutate.jobs_of(set_folder)}


def run_one(work) -> dict:
    """One program of one question on the local backend."""
    job, digest = work
    from b20_exec import canon
    from b20_grade.backend import LocalRunner
    from b20_traps import mutate

    found = programs().get(digest)
    if found is None:
        return {"task_id": job["task"]["task_id"], "code_sha256": digest,
                "exit_status": "missing_program", "result_vars_sha256": None}
    path, family = found
    contract = mutate.contract_of(family, job.get("variant"), path.name == "naive.py"
                                  and family not in ("trap_free", "null_effect"))
    execution = LocalRunner()(path.read_bytes().decode("utf-8"), job["tables"], contract,
                              job["task"]["task_id"],
                              Path(job["task"]["tables"][0]["path"]).parent.name)
    ok = execution["exit_status"] == "ok"
    return {"task_id": job["task"]["task_id"], "code_sha256": digest,
            "exit_status": execution["exit_status"],
            "result_vars_sha256": canon.result_vars_sha256(execution["result_vars"]) if ok else None}


def run_all(pairs, jobs_of_task, workers=1, one=run_one) -> list[dict]:
    work = [(jobs_of_task[task_id], digest) for task_id, digest in pairs]
    if workers > 1:
        with ProcessPoolExecutor(workers) as pool:
            return list(pool.map(one, work, chunksize=4))
    return [one(item) for item in work]


def pairs_to_record(set_folder: Path, evidence: list[dict]) -> list[tuple[str, str]]:
    """Distinct (task_id, code_sha256): a named mistake is the naive script, counted once."""
    from b20_traps import mutate

    pairs = set()
    for task_id, job in jobs_by_task(set_folder).items():
        folder = mutate.TRAPS / job["label"]["family"]
        for name in ("reference.py", "naive.py"):
            pairs.add((task_id, hashlib.sha256((folder / name).read_bytes()).hexdigest()))
    pairs |= {(r["task_id"], r["code_sha256"]) for r in evidence if r["status"] == "counted"}
    return sorted(pairs)


def differences(recorded: list[dict], replayed: list[dict]) -> list[str]:
    """One line for each recorded pair whose status or hash of ``result_vars`` is not the same."""
    key = lambda r: (r["task_id"], r["code_sha256"])  # noqa: E731
    again = {key(r): r for r in replayed}
    lines = []
    for r in recorded:
        new = again.get(key(r), {"exit_status": "not_run", "result_vars_sha256": None})
        if (new["exit_status"], new["result_vars_sha256"]) != (r["exit_status"],
                                                              r["result_vars_sha256"]):
            lines.append(f"not reproduced: task {r['task_id']} code {r['code_sha256'][:8]}: "
                         f"recorded {r['exit_status']}, now {new['exit_status']}")
    return lines


def compare(recorded: list[dict], replayed: list[dict]) -> tuple[int, int]:
    """(N, M): N of the M recorded pairs have no difference."""
    return len(recorded) - len(differences(recorded, replayed)), len(recorded)


def unrecordable(rows: list[dict]) -> list[dict]:
    """Rows that depend on the machine or the checkout, not on the program: never recorded."""
    return [r for r in rows if r["exit_status"] in ("timeout", "missing_program")]


def read_ndjson(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("command", choices=("record", "check"))
    parser.add_argument("--set", type=Path, required=True, dest="folder")
    parser.add_argument("--mutants", type=Path)
    parser.add_argument("--recorded", type=Path, default=RECORDED)
    parser.add_argument("--out", type=Path, default=RECORDED)
    parser.add_argument("--jobs", type=int, default=1)
    args = parser.parse_args(argv)
    tasks = jobs_by_task(args.folder)
    if args.command == "record":
        if args.mutants is None:
            parser.error("record needs --mutants")
        if args.out.exists():
            print("refused: the record exists; results are never overwritten", file=sys.stderr)
            return 2
        rows = run_all(pairs_to_record(args.folder, read_ndjson(args.mutants)), tasks, args.jobs)
        if bad := unrecordable(rows):
            print(f"refused: {len(bad)} of {len(rows)} programs timed out or are missing; "
                  "nothing was written", file=sys.stderr)
            return 1
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_bytes("".join(json.dumps(r, sort_keys=True, separators=(",", ":")) + "\n"
                                     for r in rows).encode("utf-8"))
        print(f"recorded {len(rows)} programs")
        return 0
    recorded = read_ndjson(args.recorded)
    replayed = run_all([(r["task_id"], r["code_sha256"]) for r in recorded], tasks, args.jobs)
    for line in differences(recorded, replayed):
        print(line)
    same, total = compare(recorded, replayed)
    print(f"reproduced {same} of {total}")
    return 0 if same == total and total else 1


if __name__ == "__main__":
    sys.exit(main())
