"""AC8: no manifest of a program of the agent has the backend ``local``. Reads local files only.

    python tools/check_ac8.py --run-id RUN --exec DIR --records DIR_OR_FILE [--out FILE]

``--exec`` is a copy of ``exec/`` of the run bucket (``<exec_id>/manifest.json``). ``--records`` is a copy
of ``side/`` of the run folder, or the detail file of the run; they name the executions the run made, so
that a copy of ``exec/`` with manifests missing does not pass. May be given more than once.

Prints counts and one of ``AC8: met`` (exit 0), ``AC8: not met`` (exit 1) or ``AC8: not run`` (exit 3, there
is nothing to check). Met needs records of every attempt of ``agent-contrast``, a manifest for every
execution they name, and every manifest of the run valid, with a model and not on ``local``.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from b20_exec import manifest as manifests

CONFIG = ROOT / "b20_agent" / "config-v1.json"
SUITE = "agent-contrast"
RUN_ID = re.compile(r"b20-[0-9]{8}T[0-9]{6}Z-[0-9a-f]{8}")
EXEC_ID = re.compile(r"[0-9a-f]{16}")
EXIT = {"met": 0, "not met": 1, "not run": 3}


def planned_attempts() -> int:
    suite = json.loads(CONFIG.read_text(encoding="utf-8"))["suites"][SUITE]
    return suite["questions"] * suite["trials"]


def read_records(sources: list[Path], run_id: str) -> tuple[set, set, int]:
    """(finished attempts, exec_ids they name, unreadable records) of the run."""
    attempts, named, bad = set(), set(), 0
    for source in sources:
        files = sorted(source.rglob("*.json")) if source.is_dir() else [source] if source.is_file() else []
        for path in files:
            try:
                text = path.read_text(encoding="utf-8")
                lines = text.splitlines() if path.suffix == ".ndjson" else [text]
                records = [json.loads(line) for line in lines if line.strip()]
            except (OSError, ValueError):
                bad += 1
                continue
            for record in records:
                if not isinstance(record, dict) or not isinstance(record.get("run_id"), str):
                    bad += 1
                    continue
                if record["run_id"] != run_id or "discarded" in record:
                    continue
                ids, task, trial = (record.get(k) for k in ("exec_ids", "task_id", "trial_no"))
                if not (isinstance(ids, list) and isinstance(task, str) and isinstance(trial, int)
                        and all(isinstance(i, str) and EXEC_ID.fullmatch(i) for i in ids)):
                    bad += 1
                    continue
                attempts.add((task, trial))
                named.update(ids)
    return attempts, named, bad


def check(run_id: str, exec_dir: Path, records: list[Path], planned: int) -> dict:
    """Counts, the status and the reasons for it. Holds no path and no value of a program."""
    paths = sorted(exec_dir.rglob("manifest.json")) if exec_dir.is_dir() else []
    attempts, named, bad_records = read_records(records, run_id)
    found, digests = set(), []
    local_of_agent = invalid = of_run = local_of_run = without_model = 0
    for path in paths:
        try:
            data = path.read_bytes()
            item = json.loads(data)
            if not isinstance(item, dict):
                raise ValueError("not an object")
        except (OSError, ValueError):
            invalid += 1
            continue
        in_run = item.get("run_id") == run_id
        # Looked at before the schema: the schema refuses this pair, and it is what AC8 is about.
        if item.get("model_id") is not None and item.get("backend") == "local":
            local_of_agent += 1
        if in_run:
            of_run += 1
            digests.append(hashlib.sha256(data).hexdigest())
            local_of_run += item.get("backend") == "local"
            without_model += item.get("model_id") is None
        try:
            manifests.validate(item)
            if item["exec_id"] != path.parent.name or item["exec_id"] in found:
                raise manifests.ManifestError("exec_id is not that of its folder, or is there twice")
        except manifests.ManifestError:
            invalid += 1
            continue
        if in_run:
            found.add(item["exec_id"])

    unfinished = 0
    if exec_dir.is_dir():
        unfinished = sum(1 for folder in exec_dir.iterdir()
                         if folder.is_dir() and not (folder / "manifest.json").is_file())

    reasons = []
    if local_of_agent or local_of_run:
        reasons.append("a program of the agent ran on local")
    if invalid:
        reasons.append("a manifest is unreadable or not a valid sandbox-run/v1")
    if without_model:
        reasons.append("a manifest of the run names no model")
    if bad_records:
        reasons.append("a record of the run is unreadable")
    if paths and not of_run:
        reasons.append("no manifest of this run")
    if paths and len(attempts) != planned:
        reasons.append(f"records of {len(attempts)} of {planned} attempts")
    if paths and not named:
        reasons.append("the records name no execution")
    if paths and named - found:
        reasons.append("an execution of the records has no valid manifest")

    if local_of_agent or local_of_run:
        status = "not met"
    elif not paths:
        status, reasons = "not run", ["no manifest to check"]
    else:
        status = "not met" if reasons else "met"
    return {
        "check": "B20-AC8", "status": status, "reasons": reasons, "run_id": run_id,
        "manifests_read": len(paths), "manifests_of_run": of_run,
        "manifests_of_run_on_local": local_of_run, "manifests_of_a_model_on_local": local_of_agent,
        "manifests_invalid": invalid, "manifests_of_run_without_model": without_model,
        "folders_without_manifest": unfinished, "attempts_recorded": len(attempts),
        "attempts_planned": planned, "records_unreadable": bad_records,
        "executions_named": len(named), "executions_named_without_manifest": len(named - found),
        "manifests_of_run_sha256": hashlib.sha256("\n".join(sorted(digests)).encode()).hexdigest()
        if digests else None,
    }


def run_id_argument(value: str) -> str:
    if not RUN_ID.fullmatch(value):
        raise argparse.ArgumentTypeError("not a run_id of Brief 20")
    return value


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--run-id", required=True, type=run_id_argument)
    parser.add_argument("--exec", required=True, type=Path, dest="exec_dir")
    parser.add_argument("--records", required=True, type=Path, action="append")
    parser.add_argument("--out", type=Path, help="also write the counts as JSON")
    args = parser.parse_args(argv)
    result = check(args.run_id, args.exec_dir, args.records, planned_attempts())
    if args.out is not None:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8",
                            newline="\n")
    for key, value in result.items():
        if key not in ("check", "status", "reasons"):
            print(f"{key}: {value}")
    print(f"AC8: {result['status']}" + (f" ({'; '.join(result['reasons'])})" if result["reasons"] else ""))
    return EXIT[result["status"]]


if __name__ == "__main__":
    sys.exit(main())
