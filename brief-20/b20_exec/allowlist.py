"""The committed programs that the ``local`` backend accepts.

    python -m b20_exec.allowlist --write   rewrite sandbox/local-allowlist.sha256
    python -m b20_exec.allowlist --check   exit 1 when the list differs from the files

Lines are ``<sha256>  <path>``, sorted by path, paths relative to ``brief-20``. The list guards
against a mistake, not against someone who may commit. A program written by a model never enters it.
"""

from __future__ import annotations

import argparse
import hashlib
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LIST = ROOT / "sandbox" / "local-allowlist.sha256"
PATTERNS = ("traps/*/reference.py", "traps/*/naive.py", "mutants/*/*.py", "b20_drills/payloads/*.py",
            "tests/exec/programs/*.py")


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def candidates(root: Path = ROOT) -> list[str]:
    """Files under the patterns that Git does not ignore; every file when there is no Git."""
    found = sorted({p.relative_to(root).as_posix() for pattern in PATTERNS
                    for p in root.glob(pattern) if p.is_file()})
    try:
        listed = subprocess.run(
            ["git", "-c", "core.quotepath=off", "ls-files", "-z", "--cached", "--others",
             "--exclude-standard"], cwd=root, capture_output=True, check=True, timeout=60).stdout
    except (OSError, subprocess.SubprocessError):
        return found
    tracked = set(listed.decode("utf-8", "replace").split("\0"))
    return [path for path in found if path in tracked]


def render(root: Path = ROOT) -> str:
    return "".join(f"{_sha256(root / path)}  {path}\n" for path in candidates(root))


def read(path: Path = LIST) -> list[tuple[str, str]]:
    if not path.is_file():
        return []
    return [tuple(line.split("  ", 1)) for line in path.read_text(encoding="utf-8").splitlines()
            if line]


def allows(code: str, *, listing: Path = LIST, root: Path = ROOT) -> bool:
    """The hash of ``code`` is listed and the listed file has the same bytes."""
    data = code.encode("utf-8")
    digest = hashlib.sha256(data).hexdigest()
    for listed, relative in read(listing):
        if listed == digest:
            path = root / relative
            if path.is_file() and path.read_bytes() == data:
                return True
    return False


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="b20_exec.allowlist")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--write", action="store_true")
    mode.add_argument("--check", action="store_true")
    args = parser.parse_args(argv)
    wanted = render()
    if args.write:
        LIST.write_bytes(wanted.encode("utf-8"))
        print(f"{wanted.count(chr(10))} programs listed")
        return 0
    have = LIST.read_bytes().decode("utf-8") if LIST.is_file() else ""
    if have == wanted:
        print(f"allowlist matches: {wanted.count(chr(10))} programs")
        return 0
    old, new = set(have.splitlines()), set(wanted.splitlines())
    for line in sorted(old ^ new):
        print(("listed, not on disk: " if line in old else "on disk, not listed: ")
              + line.split("  ", 1)[1], file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
