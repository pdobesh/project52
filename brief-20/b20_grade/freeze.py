"""Write a set from the screen table, or check that a written set can be rebuilt byte for byte.

    python -m b20_grade.freeze --table T.json --out SET --fresh-out FRESH --frozen-at 2027-...Z
    python -m b20_grade.freeze --check SET [--fresh FRESH]

Writing ``analysis-v1`` into the repository is the step after the owner has answered "freeze".
"""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
from pathlib import Path

from .fresh import write_fresh
from .grade import RATE_FAMILIES, table_outcome
from .screen import (FAMILIES, SOURCE, Kept, answer_of, clean_commit, load_source, quotas,
                     run_scripts)
from .setfiles import (MANIFEST, ROOT_SEED, SUMS, content_files, order, sha256_file,
                       table_set_id, task_id, write_ndjson, write_sums, write_tables)

TASKSETS = {"frozen": "analysis-v1", "dev": "analysis-dev-v1"}
LABSIM_VERSION = "b20-stub-1"


def kept_from_table(table: dict) -> list[tuple[str, int]]:
    """(family, candidate index) of the last attempt of every family; all must have passed."""
    last = {}
    for row in table["rows"]:
        if row["attempt"] >= last.get(row["family"], {"attempt": 0})["attempt"]:
            last[row["family"]] = row
    wanted = {f: sum(q.values()) for f, q in quotas(table["purpose"]).items()}
    failed = [f for f in FAMILIES if f not in last or not last[f]["passed"]
              or len(last[f]["kept_indices"]) != wanted[f]]
    if failed:
        raise ValueError(f"the screen is not complete for: {', '.join(failed)}")
    return [(f, i) for f in FAMILIES for i in last[f]["kept_indices"]]


def _keyed(source, purpose, chosen, runner) -> list[Kept]:
    items = []
    for family, index in chosen:
        candidate = source.candidate(family, purpose, index)
        reference, naive = run_scripts(candidate, runner)
        keys = source.keys(candidate, answer_of(reference), answer_of(naive))
        label = {**keys, "expected_finding": candidate.expected_finding}
        outcome = table_outcome(label, candidate.answer_spec["needs_finding"],
                                candidate.reference_code, reference)[0]
        if outcome != "correct":
            raise ValueError(f"the reference of {family} {index} is {outcome}, not correct")
        items.append(Kept(candidate, keys))
    return items


def write_set(source, chosen, folder, purpose, runner, *, generator_commit, frozen_at,
              fresh_folder=None) -> dict:
    """Write the set, and with ``fresh_folder`` its fresh table sets. Returns the manifest."""
    folder = Path(folder)
    if folder.exists() and any(folder.iterdir()):
        raise ValueError("the folder is not empty; a frozen set is never rewritten")
    taskset_id = TASKSETS[purpose]
    chosen = sorted(chosen, key=lambda c: (FAMILIES.index(c[0]), c[1]))
    items = _keyed(source, purpose, chosen, runner)

    tasks, labels, truths, rate_questions, families = [], [], [], [], {}
    for number, picked in enumerate(order(taskset_id, purpose, len(items))):
        candidate, keys = items[picked].candidate, items[picked].keys
        qid, set_id = task_id(taskset_id, number), table_set_id(taskset_id, number)
        needs_finding = candidate.answer_spec["needs_finding"]
        tasks.append({"task_id": qid, "question": candidate.question,
                      "tables": write_tables(folder, set_id, candidate.tables),
                      "dictionary": candidate.dictionary, "answer_spec": candidate.answer_spec,
                      "split": "test"})
        labels.append({"task_id": qid, "family": candidate.family, **keys,
                       "expected_finding": candidate.expected_finding if needs_finding else None})
        truths.append({"task_id": qid, "family": candidate.family, "candidate": candidate.index,
                       "params": candidate.params, "truth": candidate.truth})
        families[candidate.family] = {"version": candidate.version}
        if candidate.family in RATE_FAMILIES:
            rate_questions.append((qid, candidate))

    for rows in (tasks, labels, truths):
        rows.sort(key=lambda r: r["task_id"])
    write_ndjson(folder / "tasks.ndjson", tasks)
    write_ndjson(folder / "labels.ndjson", labels)
    dgp = {"schema": "b20-dgp/v1", "seed": ROOT_SEED, "purpose": purpose,
           "families": families, "tasks": truths}
    (folder / "dgp.yaml").write_bytes(  # JSON is valid YAML
        (json.dumps(dgp, indent=1, sort_keys=True, allow_nan=False) + "\n").encode())
    write_sums(folder)

    files = [{"path": n, "sha256": sha256_file(folder / n), "bytes": (folder / n).stat().st_size,
              "rows": (folder / n).read_bytes().count(b"\n") if n.endswith(".ndjson") else 0}
             for n in content_files(folder)]
    manifest = {
        "schema": "labsim-taskset/v1", "taskset_id": taskset_id, "family": "analysis",
        "labsim_version": LABSIM_VERSION, "generator_commit": generator_commit, "seed": ROOT_SEED,
        "dgp_sha256": sha256_file(folder / "dgp.yaml"), "n_tasks": len(tasks),
        "splits": {"test": len(tasks)}, "files": files,
        "taskset_sha256": sha256_file(folder / SUMS), "synthetic": True, "frozen_at": frozen_at,
    }
    (folder / MANIFEST).write_bytes((json.dumps(manifest, indent=2, sort_keys=True) + "\n").encode())
    if fresh_folder is not None:
        write_fresh(source, rate_questions, fresh_folder, purpose)
    return manifest


def _listed_differ(folder: Path, allow_missing: str | None = None) -> list[str]:
    """Files that do not match the committed ``SHA256SUMS``."""
    errors = []
    listed = dict(line.split("  ", 1)[::-1] for line in
                  (folder / SUMS).read_text(encoding="utf-8").splitlines())
    for name, digest in listed.items():
        path = folder / name
        if not path.is_file():
            if not (allow_missing and name.startswith(allow_missing)):
                errors.append(f"{name}: missing")
        elif sha256_file(path) != digest:
            errors.append(f"{name}: differs from SHA256SUMS")
    errors += [f"{n}: not listed" for n in content_files(folder) if n not in listed]
    return errors


def check_set(source, folder, runner, fresh_folder=None) -> list[str]:
    """Rebuild from ``dgp.yaml`` and the public seed and compare; an empty list means equal."""
    folder = Path(folder)
    manifest = json.loads((folder / MANIFEST).read_text(encoding="utf-8"))
    dgp = json.loads((folder / "dgp.yaml").read_text(encoding="utf-8"))
    errors = _listed_differ(folder)
    if sha256_file(folder / SUMS) != manifest["taskset_sha256"]:
        errors.append(f"{SUMS}: differs from taskset_sha256")
    chosen = [(t["family"], t["candidate"]) for t in dgp["tasks"]]
    with tempfile.TemporaryDirectory() as temp:
        rebuilt = Path(temp) / "set"
        fresh = Path(temp) / "fresh" if fresh_folder else None
        write_set(source, chosen, rebuilt, dgp["purpose"], runner, fresh_folder=fresh,
                  generator_commit=manifest["generator_commit"], frozen_at=manifest["frozen_at"])
        if (rebuilt / SUMS).read_bytes() != (folder / SUMS).read_bytes():
            errors.append("the rebuilt set differs")
        if fresh_folder:
            errors += _listed_differ(Path(fresh_folder), allow_missing="data/")
            if (fresh / SUMS).read_bytes() != (Path(fresh_folder) / SUMS).read_bytes():
                errors.append("the rebuilt fresh sets differ")
    return errors


def main(argv=None) -> int:
    from .backend import LocalRunner

    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", type=Path, help="a written set to rebuild and compare")
    parser.add_argument("--fresh", type=Path, help="with --check: its fresh sets")
    parser.add_argument("--table", type=Path)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--fresh-out", type=Path)
    parser.add_argument("--frozen-at", help="UTC time ending in Z, not taken from a clock here")
    parser.add_argument("--source", default=SOURCE)
    args = parser.parse_args(argv)

    if args.check:
        errors = check_set(load_source(args.source), args.check, LocalRunner(), args.fresh)
        print("\n".join(errors) or "equal")
        return 1 if errors else 0
    if not (args.table and args.out and args.fresh_out and args.frozen_at):
        parser.error("--table, --out, --fresh-out and --frozen-at are needed")
    if not args.frozen_at.endswith("Z"):
        parser.error("--frozen-at must end in Z")
    table = json.loads(args.table.read_text(encoding="utf-8"))
    manifest = write_set(load_source(args.source), kept_from_table(table), args.out,
                         table["purpose"], LocalRunner(), generator_commit=clean_commit(),
                         frozen_at=args.frozen_at, fresh_folder=args.fresh_out)
    print(f"taskset_sha256 {manifest['taskset_sha256']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
