"""Parity gate and no-pickle gate. Standard library only."""
import ast
import bz2
import gzip
import io
import lzma
import pickletools
import zipfile
import zlib
from pathlib import Path

PARITY_TOLERANCE = 1e-5
BANNED_MODULES = frozenset(["pickle", "_pickle", "cPickle", "joblib", "dill", "cloudpickle", "shelve"])


class GateError(RuntimeError):
    pass


def parity_check(labels_a, probs_a, labels_b, probs_b, tol=PARITY_TOLERANCE) -> dict:
    """Same label and probabilities within `tol` on every row, else GateError."""
    labels_a, labels_b = list(labels_a), list(labels_b)
    probs_a, probs_b = list(probs_a), list(probs_b)
    rows = len(labels_a)
    if not rows or not (rows == len(labels_b) == len(probs_a) == len(probs_b)):
        raise GateError("parity: empty input or different row counts")
    unequal, worst = 0, 0.0
    for label_a, p_a, label_b, p_b in zip(labels_a, probs_a, labels_b, probs_b):
        unequal += int(label_a) != int(label_b)
        p_a, p_b = list(p_a), list(p_b)
        if len(p_a) != len(p_b):
            raise GateError("parity: different number of classes")
        for first, second in zip(p_a, p_b):
            diff = abs(float(first) - float(second))
            if not diff <= tol:  # also catches NaN
                raise GateError(f"parity: probability difference {diff} above {tol}")
            worst = max(worst, diff)
    if unequal:
        raise GateError(f"parity: {unequal} of {rows} labels differ")
    return {"rows": rows, "labels_equal": rows, "max_abs_diff": worst, "tolerance": tol}


def _is_pickle(data: bytes, depth: int = 0) -> bool:
    if len(data) < 2 or depth > 3:
        return False
    if data[0] == 0x80 and data[1] in (2, 3, 4, 5):
        return True
    if data.startswith(b"\x93NUMPY"):
        return b"'|O" in data[:4096]
    try:
        if data.startswith(b"\x1f\x8b"):
            return _is_pickle(gzip.decompress(data), depth + 1)
        if data.startswith(b"BZh"):
            return _is_pickle(bz2.decompress(data), depth + 1)
        if data.startswith(b"\xfd7zXZ\x00"):
            return _is_pickle(lzma.decompress(data), depth + 1)
        if data[0] == 0x78 and data[1] in (0x01, 0x5E, 0x9C, 0xDA):
            return _is_pickle(zlib.decompress(data), depth + 1)
        if data.startswith(b"PK\x03\x04"):
            with zipfile.ZipFile(io.BytesIO(data)) as archive:
                return any(name.endswith(".pkl") or _is_pickle(archive.read(name), depth + 1)
                           for name in archive.namelist())
    except Exception:  # not really compressed: fall through to the opcode check
        pass
    # Protocols 0 and 1 have no header: the whole file must disassemble with a sound stack.
    if not data.endswith(b"."):
        return False
    try:
        stream = io.BytesIO(data)
        pickletools.dis(stream, out=io.StringIO())
    except Exception:
        return False
    return stream.tell() == len(data)


def _imports(source: str):
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            yield from (alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            yield node.module
            yield from (f"{node.module}.{alias.name}" for alias in node.names)
        elif (isinstance(node, ast.Call) and node.args
              and isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str)
              and getattr(node.func, "id", getattr(node.func, "attr", None))
              in ("__import__", "import_module")):
            yield node.args[0].value


def pickle_findings(root) -> list:
    """Pickle or joblib files (by content) and imports of their modules under `root`."""
    root = Path(root)
    findings = []
    for path in sorted(root.rglob("*")):
        relative = path.relative_to(root)
        if not path.is_file() or any(part == "__pycache__" or part.startswith(".")
                                     for part in relative.parts):
            continue
        data = path.read_bytes()
        if _is_pickle(data):
            findings.append(f"pickle content: {relative.as_posix()}")
        if path.suffix == ".py":
            banned = sorted({name for name in _imports(data.decode("utf-8-sig"))
                             if BANNED_MODULES & set(name.split("."))})
            findings += [f"banned import {name}: {relative.as_posix()}" for name in banned]
    return findings


def require_no_pickle(*roots) -> None:
    findings = [item for root in roots for item in pickle_findings(root)]
    if findings:
        raise GateError("no-pickle gate: " + "; ".join(findings))
