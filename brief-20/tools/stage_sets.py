"""Put the table sets of the analyst into its staging folder: ``stage_sets.py <stage>/sets``.

``drills`` is built from ``b20_drills/data``. ``frozen`` and ``dev`` are copies of the committed sets without labels, parameters and manifest.
The fresh tables are not in Git: they are generated here from the public seed and must match the
committed ``SHA256SUMS`` of ``fixtures/fresh-v1``. Only ``sets.ndjson``, ``SHA256SUMS`` and the
tables go into the package.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sys
import tempfile
from pathlib import Path

BRIEF = Path(__file__).resolve().parents[1]
SETS = BRIEF / "fixtures" / "labsim" / "v1"
FRESH = BRIEF / "fixtures" / "fresh-v1"
DRILLS = BRIEF / "b20_drills" / "data"
COPIED = {"frozen": SETS / "analysis-v1", "dev": SETS / "analysis-dev-v1"}


class StageError(Exception):
    pass


def copy_set(source: Path, target: Path) -> int:
    """``tasks.ndjson``, ``SHA256SUMS`` and the tables that the task rows name, nothing else."""
    target.mkdir(parents=True)
    for name in ("tasks.ndjson", "SHA256SUMS"):
        shutil.copyfile(source / name, target / name)
    count = 0
    for line in (source / "tasks.ndjson").read_text(encoding="utf-8").splitlines():
        for entry in json.loads(line)["tables"] if line else []:
            path = target / entry["path"]
            path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source / entry["path"], path)
            count += 1
    return count


def build_drills(source: Path, target: Path) -> int:
    """The set of the sandbox drills (``task.json`` and its table) in the layout of a table set."""
    task = json.loads((source / "task.json").read_text(encoding="utf-8"))
    files = {"tasks.ndjson": (json.dumps(task, sort_keys=True) + "\n").encode("utf-8")}
    for entry in task["tables"]:
        files[entry["path"]] = (source / f"{entry['name']}.csv").read_bytes()
    for relative, data in files.items():
        (target / relative).parent.mkdir(parents=True, exist_ok=True)
        (target / relative).write_bytes(data)
    sums = "".join(f"{hashlib.sha256(data).hexdigest()}  {name}\n" for name, data in sorted(files.items()))
    (target / "SHA256SUMS").write_bytes(sums.encode("ascii"))
    return len(task["tables"])


def build_fresh(frozen: Path, committed: Path, target: Path) -> int:
    """Generate the fresh tables of ``frozen`` and compare with the committed sums."""
    sys.path.insert(0, str(BRIEF))
    from b20_grade.freeze import load_source
    from b20_grade.fresh import write_fresh
    from b20_grade.grade import RATE_FAMILIES
    from b20_grade.screen import SOURCE

    dgp = json.loads((frozen / "dgp.yaml").read_text(encoding="utf-8"))
    source = load_source(SOURCE)
    questions = [(t["task_id"], source.candidate(t["family"], dgp["purpose"], t["candidate"]))
                 for t in dgp["tasks"] if t["family"] in RATE_FAMILIES]
    with tempfile.TemporaryDirectory() as folder:
        built = Path(folder)
        write_fresh(source, questions, built, dgp["purpose"])
        if (built / "SHA256SUMS").read_bytes() != (committed / "SHA256SUMS").read_bytes():
            raise StageError("the generated fresh sets differ from fixtures/fresh-v1/SHA256SUMS")
        target.mkdir(parents=True)
        for name in ("sets.ndjson", "SHA256SUMS"):
            shutil.copyfile(built / name, target / name)
        shutil.copytree(built / "data", target / "data")
    return len(questions)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("target", type=Path)
    args = parser.parse_args(argv)
    try:
        print(f"drills: {build_drills(DRILLS, args.target / 'drills')} tables")
    except (OSError, KeyError, ValueError) as error:
        print(f"stage_sets: {type(error).__name__}: {error}", file=sys.stderr)
        return 1
    if not (COPIED["frozen"] / "manifest.json").is_file():
        # Not an error: a failing build would stop the stacks of every brief.
        print("WARNING: no frozen set yet, the analyst package holds only the drill table. Do not deploy it.",
              file=sys.stderr)
        return 0
    try:
        for name, source in COPIED.items():
            if (source / "tasks.ndjson").is_file():
                print(f"{name}: {copy_set(source, args.target / name)} tables")
        count = build_fresh(COPIED["frozen"], FRESH, args.target / "fresh")
        print(f"fresh: sets of {count} questions")
    except (StageError, OSError, KeyError, ValueError) as error:
        print(f"stage_sets: {type(error).__name__}: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
