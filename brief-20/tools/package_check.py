"""Check what goes into the two zips, and write them. Standard library only.

    python package_check.py check sandbox <stage>
    python package_check.py check analyst <stage>
    python package_check.py zip <stage> <file.zip>

The files of this brief are an exact list. Everything else is a library, and no file of any kind
may carry the name of a file that holds labels or parameters.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import zipfile
from pathlib import Path

MAX_UNPACKED = 230 * 1000 * 1000  # our own cap under the 250 MB of Lambda
MAX_SETS = 150 * 1000 * 1000
MAX_QUESTION_CSV = 2_500_000
MAX_FRESH_ROWS = 2000

# Path in the package: path in brief-20.
COMMON = {f"b20_exec/{n}.py": f"b20_exec/{n}.py" for n in ("__init__", "canon", "response_check")}
OWN = {
    "sandbox": {
        **COMMON,
        "b20_exec/lambda_sandbox.py": "b20_exec/lambda_sandbox.py",
        "runner.py": "sandbox/runner.py",
        "b20_rt.py": "sandbox/b20_rt.py",
    },
    "analyst": {
        **COMMON,
        **{f"b20_exec/{n}.py": f"b20_exec/{n}.py"
           for n in ("lambda_analyst", "table_store", "relations", "contract", "manifest")},
        # For the caps of the limits and the hash of the executor contract; nothing runs there.
        "runner.py": "sandbox/runner.py",
        "executor-contract-v1.md": "sandbox/executor-contract-v1.md",
        "contracts/sandbox-run-v1.schema.json": "contracts/sandbox-run-v1.schema.json",
        "contracts/analysis-contract-v1.schema.json": "contracts/analysis-contract-v1.schema.json",
    },
}
OWN_FOLDERS = ("b20_exec", "contracts", "sets")
FORBIDDEN_NAME = re.compile(r"(labels[^/]*\.ndjson|dgp\.ya?ml|fresh-map\.ndjson)\Z")
FORBIDDEN_TOP = ("b20_grade", "b20_traps", "b20_verify", "b20_agent", "b20_drills", "traps",
                 "fixtures")
SET_FILE = re.compile(
    r"sets/(frozen|dev|drills)/(tasks\.ndjson|SHA256SUMS|data/[0-9a-f]{16}/[a-z][a-z0-9_]{0,31}\.csv)\Z"
    r"|sets/fresh/(sets\.ndjson|SHA256SUMS|data/[0-9a-f]{16}/[a-z][a-z0-9_]{0,31}\.csv)\Z")
FAMILIES = (
    "simpson_reversal", "confounding", "collider", "regression_to_mean", "multiple_testing",
    "optional_stopping", "survivorship", "duplicate_leakage", "unit_mixup", "sentinel_outliers",
    "censoring", "pseudo_replication", "trap_free", "null_effect")


class PackageError(Exception):
    pass


def files_of(stage: Path) -> dict[str, Path]:
    return {p.relative_to(stage).as_posix(): p for p in sorted(stage.rglob("*"), key=lambda p: p.relative_to(stage).parts)
            if p.is_file() and "__pycache__" not in p.parts}


def _strings(value):
    """The string values of a JSON document; the names of fields are the same for every question."""
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for item in value.values():
            yield from _strings(item)
    elif isinstance(value, list):
        for item in value:
            yield from _strings(item)


def _names_a_family(text: str) -> bool:
    text = text.lower()
    return any(family in text for family in FAMILIES)


def _check_sets(files: dict[str, Path]) -> None:
    sums, per_folder = {}, {}
    for name, path in files.items():
        if not name.startswith("sets/"):
            continue
        if not SET_FILE.match(name):
            raise PackageError(f"not a file of a table set: {name}")
        _, folder, relative = name.split("/", 2)
        per_folder.setdefault(folder, {})[relative] = path
    for folder, found in per_folder.items():
        if "SHA256SUMS" not in found:
            raise PackageError(f"sets/{folder} has no SHA256SUMS")
        listed = found["SHA256SUMS"].read_text(encoding="utf-8").splitlines()
        sums = dict(line.split("  ", 1)[::-1] for line in listed if line)
        sizes = {}
        for relative, path in found.items():
            if relative == "SHA256SUMS":
                continue
            data = path.read_bytes()
            if hashlib.sha256(data).hexdigest() != sums.get(relative):
                raise PackageError(f"sets/{folder}/{relative} differs from SHA256SUMS")
            text = data.decode("utf-8")
            if relative.endswith(".csv"):
                sizes.setdefault(relative.split("/")[1], 0)
                sizes[relative.split("/")[1]] += len(data)
                if folder == "fresh" and data.count(b"\n") - 1 > MAX_FRESH_ROWS:
                    raise PackageError(f"a fresh table has more than {MAX_FRESH_ROWS} rows")
                leak = _names_a_family(text)
            else:
                leak = any(_names_a_family(s) for line in text.splitlines() if line
                           for s in _strings(json.loads(line)))
            if leak:
                raise PackageError(f"sets/{folder}/{relative} names a family")
        if sizes and max(sizes.values()) > MAX_QUESTION_CSV:
            raise PackageError(f"the tables of one set exceed {MAX_QUESTION_CSV} bytes")
    total = sum(p.stat().st_size for found in per_folder.values() for p in found.values())
    if total > MAX_SETS:
        raise PackageError(f"the table sets have {total} bytes, the limit is {MAX_SETS}")


def check(kind: str, stage: Path) -> int:
    """Raise ``PackageError`` or return the unpacked size."""
    files = files_of(stage)
    own = OWN[kind]
    missing = sorted(set(own) - set(files))
    if missing:
        raise PackageError(f"missing in the package: {', '.join(missing)}")
    for name in files:
        top = name.split("/", 1)[0]
        if FORBIDDEN_NAME.search(name) or top in FORBIDDEN_TOP:
            raise PackageError(f"forbidden file: {name}")
        if top in OWN_FOLDERS and name not in own and not (kind == "analyst" and top == "sets"):
            raise PackageError(f"not on the list of the package: {name}")
        if "/" not in name and name in ("reference.py", "naive.py", "tasks.ndjson"):
            raise PackageError(f"forbidden file: {name}")
    if kind == "analyst":
        _check_sets(files)
    size = sum(path.stat().st_size for path in files.values())
    if size > MAX_UNPACKED:
        raise PackageError(f"unpacked size {size} is above {MAX_UNPACKED}")
    return size


def zip_folder(stage: Path, target: Path) -> str:
    """The same bytes for the same files: fixed order, times and modes."""
    with zipfile.ZipFile(target, "w") as archive:
        for name, path in files_of(stage).items():
            info = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
            info.create_system = 3
            mode = 0o755 if name.endswith(".so") or ".so." in name else 0o644
            info.external_attr = (0o100000 | mode) << 16
            archive.writestr(info, path.read_bytes(), zipfile.ZIP_DEFLATED, 9)
    return hashlib.sha256(target.read_bytes()).hexdigest()


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)
    one = commands.add_parser("check")
    one.add_argument("kind", choices=sorted(OWN))
    one.add_argument("stage", type=Path)
    two = commands.add_parser("zip")
    two.add_argument("stage", type=Path)
    two.add_argument("target", type=Path)
    commands.add_parser("list").add_argument("kind", choices=sorted(OWN))
    args = parser.parse_args(argv)
    try:
        if args.command == "list":
            for target, source in sorted(OWN[args.kind].items()):
                print(f"{source}\t{target}")
        elif args.command == "check":
            print(f"{args.kind}: unpacked_bytes={check(args.kind, args.stage)}")
        else:
            digest = zip_folder(args.stage, args.target)
            print(f"{args.target.name}: zip_bytes={args.target.stat().st_size} sha256={digest}")
    except (PackageError, OSError, ValueError) as error:
        print(f"package_check: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
