"""Checks validation/claims.yaml.

    python -m b19_score.claims_check      exit 1 and one line per fault

A claim holds `id`, `acceptance`, `requirement`, `risk`, `test`, `evidence`, `evidence_ids`, `status` and
`confirmed_by`; `note` is optional. All paths are relative to brief-19/.

`test` is a list. An entry is a file, `file::name` (a Python test function or a `run` block of a Terraform
test), or `manual: <what is done>` for a check of the owner. `evidence` is a list of files or folders.
A claim with any evidence path that is missing or empty must be `not met`.

The check reads files only and does not run the named tests. Once a gated result file or the scoring log
exists, every result row and scoring run must be newer than the time in validation/plan-tag-v1.json and carry
its plan hash (claim C19-05). That record is read, not the Git tag itself.
"""

import json
import re
import sys
from datetime import datetime
from pathlib import Path, PurePosixPath

import yaml

ROOT = Path(__file__).resolve().parents[1]
CLAIMS = "validation/claims.yaml"
IDS = tuple(f"C19-{n:02d}" for n in range(1, 16))
# A1 to A8: the acceptance checks of BRIEF.md in their order. P: a check added by PLAN.md.
ACCEPTANCE = tuple(f"A{n}" for n in range(1, 9))
STATUSES = ("met", "not met", "not run")
CONFIRMERS = ("ci", "owner")
TEXT = ("id", "acceptance", "requirement", "risk")
REQUIRED = (*TEXT, "test", "evidence", "evidence_ids", "status", "confirmed_by")
OPTIONAL = ("note",)
MANUAL = "manual:"
TAG_RECORD = "validation/plan-tag-v1.json"
# The files the plan tag gates (control_b and drift), with the field that dates each line.
DATED = (("results/b19-control.ndjson", "occurred_at"), ("results/b19-drift.ndjson", "occurred_at"),
         ("results/detail/scoring-runs-v1.ndjson", "started_at"))


class _Loader(yaml.SafeLoader):
    pass


def _mapping(loader, node):
    keys = [loader.construct_object(key) for key, _ in node.value]
    if len(set(keys)) != len(keys):
        raise yaml.YAMLError(f"a key is given twice (line {node.start_mark.line + 1})")
    return loader.construct_mapping(node)


_Loader.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, _mapping)


def _inside(root, text):
    """The path below root, or None for a path that is absolute, leaves the folder or uses backslashes."""
    path = PurePosixPath(text)
    if not text or "\\" in text or ":" in text or path.is_absolute() or ".." in path.parts or not path.parts:
        return None
    return root.joinpath(*path.parts)


def _present(path):
    if path.is_file():
        return path.stat().st_size > 0
    return path.is_dir() and any(p.is_file() and p.stat().st_size > 0 for p in path.rglob("*"))


def _test_fault(root, entry, confirmed_by):
    if entry.startswith(MANUAL):
        if confirmed_by != "owner":
            return "a manual test needs confirmed_by: owner"
        return None if entry[len(MANUAL):].strip() else "the manual test is empty"
    name, _, case = entry.partition("::")
    path = _inside(root, name)
    if path is None or not path.is_file():
        return f"test {entry!r}: no such file"
    if not case:
        return None
    pattern = (rf'^run\s+"{re.escape(case)}"' if name.endswith(".tftest.hcl")
               else rf"^(async\s+)?def\s+{re.escape(case)}\s*\(")
    if not re.search(pattern, path.read_text(encoding="utf-8"), re.MULTILINE):
        return f"test {entry!r}: no such test in the file"
    return None


def _strings(value):
    return isinstance(value, list) and all(isinstance(v, str) and v.strip() for v in value)


def _claim_faults(root, claim):
    missing = [key for key in REQUIRED if key not in claim]
    unknown = [str(key) for key in claim if key not in (*REQUIRED, *OPTIONAL)]
    if missing or unknown:
        return [f"missing fields {missing}, unknown fields {unknown}"]
    faults = [f"{key} is empty" for key in TEXT
              if not (isinstance(claim[key], str) and claim[key].strip())]
    status, confirmed_by = claim["status"], claim["confirmed_by"]
    if status not in STATUSES:
        faults.append(f"status {status!r} is not one of {STATUSES}")
    if confirmed_by not in CONFIRMERS:
        faults.append(f"confirmed_by {confirmed_by!r} is not one of {CONFIRMERS}")
    if claim["acceptance"] not in (*ACCEPTANCE, "P"):
        faults.append(f"acceptance {claim['acceptance']!r} is unknown")
    if not _strings(claim["evidence_ids"]):
        faults.append("evidence_ids is not a list of strings")
    tests, evidence = claim["test"], claim["evidence"]
    if not (_strings(tests) and tests):
        faults.append("test is not a non-empty list of strings")
    else:
        faults += [fault for t in tests if (fault := _test_fault(root, t, confirmed_by))]
    if not (_strings(evidence) and evidence):
        faults.append("evidence is not a non-empty list of paths")
        return faults
    absent = []
    for entry in evidence:
        path = _inside(root, entry)
        if path is None:
            faults.append(f"evidence {entry!r} is not a path inside the brief")
        elif not _present(path):
            absent.append(entry)
        elif status == "not run" and entry.startswith("results/"):
            faults.append(f"'not run', but {entry} exists")
    if absent and status != "not met":
        faults.append(f"status {status!r}, but no evidence at {absent}: it is 'not met'")
    return faults


def _time(text):
    """An ISO time with a zone; anything else raises."""
    value = datetime.fromisoformat(text)
    if value.tzinfo is None:
        raise ValueError("no time zone")
    return value


def _tag_faults(root):
    files = [(name, field) for name, field in DATED if (root / name).is_file()]
    if not files:
        return []
    try:
        record = json.loads((root / TAG_RECORD).read_text(encoding="utf-8"))
        tagged_at, plan = _time(record["tagged_at"]), record["plan_sha256"]
    except (OSError, ValueError, KeyError, TypeError) as error:
        return [f"C19-05: results exist, but {TAG_RECORD} cannot be read: {type(error).__name__}"]
    found = []
    for name, field in files:
        old = other = bad = 0
        try:
            lines = (root / name).read_text(encoding="utf-8").splitlines()
        except (OSError, UnicodeDecodeError) as error:
            found.append(f"C19-05: {name} cannot be read: {type(error).__name__}")
            continue
        for text in lines:
            try:
                row = json.loads(text)
                old += _time(row[field]) <= tagged_at
                other += row["plan_sha256"] != plan
            except (ValueError, KeyError, TypeError):
                bad += 1
        counts = ((old, "not newer than the plan tag"), (other, "with another plan hash than the tag record"),
                  (bad, f"without a readable {field} and plan_sha256"))
        found += [f"C19-05: {name}: {n} of {len(lines)} lines {what}" for n, what in counts if n]
    return found


def load(root=ROOT):
    return yaml.load((Path(root) / CLAIMS).read_text(encoding="utf-8"), Loader=_Loader)


def faults(root=ROOT):
    root = Path(root)
    try:
        claims = load(root)
    except (OSError, UnicodeDecodeError, yaml.YAMLError, TypeError) as error:
        return [f"{CLAIMS} cannot be read: {type(error).__name__}: {error}"]
    if not (isinstance(claims, list) and claims and all(isinstance(c, dict) for c in claims)):
        return [f"{CLAIMS} is not a non-empty list of claims"]
    found = []
    for number, claim in enumerate(claims, 1):
        label = claim.get("id") or f"claim {number}"
        found += [f"{label}: {fault}" for fault in _claim_faults(root, claim)]
    ids = [str(c.get("id")) for c in claims]
    found += [f"{i}: the id is used twice" for i in sorted({i for i in ids if ids.count(i) > 1})]
    found += [f"{i}: the claim is missing" for i in IDS if i not in ids]
    covered = {str(c.get("acceptance")) for c in claims}
    found += [f"acceptance check {a} of BRIEF.md has no claim" for a in ACCEPTANCE if a not in covered]
    return found + _tag_faults(root)


def main(argv=(), root=ROOT):
    if argv:
        print("usage: python -m b19_score.claims_check", file=sys.stderr)
        return 2
    found = faults(root)
    if found:
        for fault in found:
            print(f"claims_check: {fault}", file=sys.stderr)
        return 1
    statuses = [c["status"] for c in load(root)]
    print(f"claims_check: {len(statuses)} claims: "
          + ", ".join(f"{statuses.count(s)} {s}" for s in STATUSES))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
