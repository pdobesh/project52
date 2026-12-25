"""Check what left the scoring workflow: downloaded job logs, summaries and score files.

    python -m holdout.leak_scan <file or folder> ...

Stricter than tests/test_leak.py, which scans the repository, where predictions for holdout tasks are public: output
of the workflow holds totals only, so any holdout task ID in it is a finding, whatever stands beside it. Prints file
and kind, never the line. Exit codes: 0 nothing found, 1 a finding, 2 the scan could not run.
"""

import hashlib
import json
import re
import sys
from pathlib import Path

from holdout.score import Paths

TASK_ID = re.compile(r"(?<![0-9a-f])[0-9a-f]{16}(?![0-9a-f])")


def findings(raw: bytes, ids: set, labels_sha: str) -> list[str]:
    found = []
    if hashlib.sha256(raw).hexdigest() == labels_sha:
        found.append("the label file itself")
    if ids.intersection(TASK_ID.findall(raw.decode("utf-8", errors="replace"))):
        found.append("the ID of a holdout task")
    return found


def scan(arguments, paths: Paths = Paths()) -> tuple[int, list]:
    """(number of files, [(path, kind)]). ValueError when there is nothing to scan or to scan for."""
    labels_sha = json.loads((paths.taskset / "manifest.json").read_bytes())["holdout_labels_sha256"]
    tasks = (paths.taskset / "tasks.holdout.ndjson").read_bytes()
    ids = {json.loads(line)["task_id"] for line in tasks.splitlines()}
    files = [(path, path.read_bytes()) for argument in map(Path, arguments)
             for path in ([argument] if not argument.is_dir() else sorted(argument.rglob("*")))
             if not path.is_dir()]
    if not files or not ids:
        raise LookupError("nothing to scan")
    return len(files), [(path, kind) for path, raw in files for kind in findings(raw, ids, labels_sha)]


def main(arguments: list[str], paths: Paths = Paths()) -> int:
    try:
        files, found = scan(arguments, paths)
    except (OSError, KeyError, ValueError):
        print("leak_scan: a path or the public part of the holdout cannot be read", file=sys.stderr)
        return 2
    except LookupError:
        print("leak_scan: nothing to scan", file=sys.stderr)
        return 2
    for path, kind in found:
        print(f"{path.as_posix()}: {kind}")
    print(f"leak_scan: {len(found)} findings in {files} files")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
