"""verifier_sha256: the hash of the frozen layer (plan phase 8, item 12).

    python -m b20_verify.lock           print the hash of the current files
    python -m b20_verify.lock --write   write VERIFIER_LOCK.json (when tuning on dev has ended)
    python -m b20_verify.lock --check   exit 1 when the files differ from the lock
"""
import hashlib
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
LOCK = ROOT / "b20_verify" / "VERIFIER_LOCK.json"
EXTRA = ("b20_exec/relations.py", "b20_exec/contract.py", "sandbox/b20_rt.py",
         "sandbox/runner.py", "contracts/analysis-contract-v1.schema.json")


def files(root=ROOT):
    own = [p for p in (root / "b20_verify").rglob("*")
           if p.is_file() and p.name != LOCK.name and "__pycache__" not in p.parts]
    paths = own + [root / e for e in EXTRA]
    missing = [e for e in EXTRA if not (root / e).is_file()]
    if missing:
        raise FileNotFoundError("files of the frozen layer are missing: %s" % ", ".join(missing))
    return {p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in paths}


def verifier_sha256(root=ROOT):
    lines = "".join("%s  %s\n" % (digest, path) for path, digest in sorted(files(root).items()))
    return hashlib.sha256(lines.encode("utf-8")).hexdigest()


def require_locked(root=ROOT):
    """Measurement calls this first and refuses to start on a mismatch."""
    lock = root / "b20_verify" / LOCK.name
    if not lock.is_file() or json.loads(lock.read_text())["verifier_sha256"] != verifier_sha256(root):
        raise RuntimeError("the verification layer does not match its lock")


if __name__ == "__main__":
    if "--check" in sys.argv:
        require_locked()
    elif "--write" in sys.argv:
        LOCK.write_text(json.dumps({"verifier_sha256": verifier_sha256()}, indent=2) + "\n",
                        encoding="utf-8", newline="\n")
    else:
        print(verifier_sha256())
