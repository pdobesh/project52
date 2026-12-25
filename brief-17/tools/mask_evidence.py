"""Masks AWS account numbers in evidence, and gates brief-17/ before a commit.

    some-command | python tools/mask_evidence.py > results/evidence.txt
    python tools/mask_evidence.py --gate .

Unlike the shared tools/mask.py it keeps ARNs and resource names and replaces only
the account number. Findings name the file and line, never the matched value.
"""

import ast
import gzip
import io
import pickletools
import re
import sys
import zipfile
import zlib
from pathlib import Path

PLACEHOLDER = "<ACCT>"

# A group of exactly 12 digits that is not part of a longer word, a hash, a decimal
# number or the last block of a UUID. JSON escapes and URL encoding count as borders.
ACCOUNT = re.compile(
    r"(?:(?<![0-9A-Za-z])|(?<=\\[nrt])|(?<=%3[Aa])|(?<=%2[Ff]))"
    r"(?<!\d\.)"
    r"(?<![0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-)"
    r"(?:[0-9]{12}|(?<![0-9A-Za-z]-)[0-9]{4}-[0-9]{4}-[0-9]{4}(?!-[0-9A-Za-z]))"  # also as the console shows it
    r"(?![0-9A-Za-z])(?!\.\d)"
)

SKIP_DIRS = {"__pycache__", ".pytest_cache", ".terraform", ".venv", "venv"}
PICKLE_SUFFIXES = {".pkl", ".pickle", ".joblib"}
PICKLE_MODULES = {"pickle", "cPickle", "_pickle", "cloudpickle", "dill", "joblib", "shelve"}


def mask(text):
    return ACCOUNT.sub(PLACEHOLDER, text)


def _is_pickle_bytes(data):
    if len(data) > 2 and data[0] == 0x80 and 2 <= data[1] <= 5:
        return True
    # Protocols 0 and 1 have no header: the whole content must parse as opcodes.
    if not data.endswith(b".") or len(data) > 1_000_000:
        return False
    stream = io.BytesIO(data)
    try:
        count = sum(1 for _ in pickletools.genops(stream))
    except Exception:
        return False
    return count >= 3 and stream.tell() == len(data)


def is_pickle(data):
    """True for a pickle, also inside gzip, zlib or zip (joblib and npz containers)."""
    try:
        if data[:2] == b"\x1f\x8b":
            return is_pickle(gzip.decompress(data))
        if data[:1] == b"\x78":
            return is_pickle(zlib.decompress(data))
        if data[:4] == b"PK\x03\x04":
            with zipfile.ZipFile(io.BytesIO(data)) as archive:
                return any(
                    Path(n).suffix in PICKLE_SUFFIXES or is_pickle(archive.read(n))
                    for n in archive.namelist()
                )
    except Exception:
        pass  # not that container after all
    return _is_pickle_bytes(data)


def pickle_imports(source):
    """Line numbers of imports of a pickle-like module."""
    lines = []
    for node in ast.walk(ast.parse(source)):
        names = []
        if isinstance(node, ast.Import):
            names = [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom) and node.level == 0:
            names = [node.module or ""]
        elif isinstance(node, ast.Call) and node.args:
            func = getattr(node.func, "id", getattr(node.func, "attr", ""))
            first = node.args[0]
            if func in {"__import__", "import_module"} and isinstance(first, ast.Constant):
                names = [str(first.value)]
        if any(n.split(".")[0] in PICKLE_MODULES for n in names):
            lines.append(node.lineno)
    return lines


def gate(root):
    """Problems found under root, as strings that hold no matched value."""
    root = Path(root)
    problems = []
    for path in sorted(root.rglob("*")):
        rel = path.relative_to(root)
        if not path.is_file() or SKIP_DIRS.intersection(rel.parts):
            continue
        name = mask(rel.as_posix())
        if name != rel.as_posix():
            problems.append(f"{name}: account number in the file name")
        data = path.read_bytes()
        for number, line in enumerate(data.decode("latin-1").split("\n"), 1):
            if ACCOUNT.search(line):
                problems.append(f"{name}:{number}: unmasked account number")
        if path.suffix.lower() in PICKLE_SUFFIXES or is_pickle(data):
            problems.append(f"{name}: pickle or joblib file")
        if path.suffix == ".py":
            try:
                problems += [f"{name}:{n}: pickle or joblib import" for n in pickle_imports(data)]
            except SyntaxError as error:
                problems.append(f"{name}:{error.lineno}: cannot parse")
    return problems


def main(argv):
    report = None
    if len(argv) == 4 and argv[2] == "--report":
        report, argv = Path(argv[3]), argv[:2]
    if argv[:1] == ["--gate"] and len(argv) == 2:
        problems = gate(argv[1])
        for problem in problems:
            print(problem, file=sys.stderr)
        if report:
            report.parent.mkdir(parents=True, exist_ok=True)
            report.write_bytes(f'{{"gate": "mask_evidence", "findings": {len(problems)}}}\n'.encode())
        return 1 if problems else 0
    if argv:
        print("usage: mask_evidence.py [--gate DIR [--report FILE]] ; without --gate it filters stdin", file=sys.stderr)
        return 2
    # Bytes in, bytes out: no newline translation on Windows.
    text = sys.stdin.buffer.read().decode("utf-8", errors="replace")
    sys.stdout.buffer.write(mask(text).encode("utf-8"))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
