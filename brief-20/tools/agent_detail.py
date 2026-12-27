"""Build the detail file of a live run from a downloaded copy of its side records. Reads local files only.

    python3 tools/agent_detail.py --side DIR [--suite agent-contrast|agent-smoke]

``--side`` is a local copy of ``runs/brief-20/<run_id>/side/`` of one run. The result is
``results/detail/b20-agent-detail.ndjson`` (or ``b20-agent-smoke-detail.ndjson``), one line per record as the
run wrote it, discarded attempts included, ordered by trial and question. ``tools/make_tables.py`` reads the
first. Pull the rows of the run first: when ``results/b20-<suite>.ndjson`` is there, the records must be of
its run and cover every attempt in it.

It refuses two records of one attempt, records of more than one run or suite, a field it does not know and any
string that could be text of a prompt or an answer. It never overwrites a file.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT_NAMES = {"agent-contrast": "b20-agent-detail.ndjson", "agent-smoke": "b20-agent-smoke-detail.ndjson"}
# The fields of b20_agent/rows.py, evals/agent_wiring.py and evals/run_suite.py.
ALWAYS = {"run_id", "task_id", "trial_no", "n_calls", "input_tokens", "output_tokens"}
FINISHED = ALWAYS | {
    "declared", "calls", "ok_runs", "accepted_submissions", "exec_ids", "code_sha256s", "contract_sha256",
    "summary_mismatch_first", "finding_codes", "replay_ok", "finding_first", "finding_verified", "rate_first",
    "rate_second", "blocked_second_outcome", "fresh_not_run"}
DISCARDED = ALWAYS | {"discarded"}
NESTED = {"state", "offered", "tool", "stop_reason", "errors", "n_run", "n_findings", "n_failures"}
# Names, codes, identifiers and hashes: no space, so no sentence passes.
TOKEN = re.compile(r"[A-Za-z0-9_.:-]{0,64}")
RUN_ID = re.compile(r"b20-[0-9]{8}T[0-9]{6}Z-[0-9a-f]{8}")
TASK_ID = re.compile(r"[0-9a-f]{16}")


class Refused(Exception):
    """The folder cannot be turned into a detail file. The message holds no value of a record."""


def _only_tokens(value) -> bool:
    if value is None or isinstance(value, (bool, int, float)):
        return True
    if isinstance(value, str):
        return TOKEN.fullmatch(value) is not None
    if isinstance(value, list):
        return all(_only_tokens(item) for item in value)
    if isinstance(value, dict):
        return set(value) <= NESTED and all(_only_tokens(item) for item in value.values())
    return False


def read_record(path: Path, suite: str) -> dict:
    name = path.name
    try:
        record = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise Refused(f"{name} is not one JSON record") from None
    if not isinstance(record, dict):
        raise Refused(f"{name} is not one JSON record")
    wanted = DISCARDED if "discarded" in record else FINISHED
    if set(record) != wanted:
        raise Refused(f"{name}: not the fields of a side record ({len(set(record) - wanted)} unknown, "
                      f"{len(wanted - set(record))} missing)")
    if not all(_only_tokens(value) for value in record.values()):
        raise Refused(f"{name}: a value could be text of a prompt or an answer")
    run_id, task_id, trial_no = record["run_id"], record["task_id"], record["trial_no"]
    if not (isinstance(run_id, str) and RUN_ID.fullmatch(run_id) and isinstance(task_id, str)
            and TASK_ID.fullmatch(task_id) and type(trial_no) is int and trial_no > 0):
        raise Refused(f"{name}: run_id, task_id or trial_no is not valid")
    if not name.startswith(f"b20-{suite}-{trial_no}-{task_id}-"):
        raise Refused(f"{name} is not a record of this attempt of {suite}")
    return record


def read_side(folder: Path, suite: str) -> list[dict]:
    """The records of one run, ordered by trial and question; the file name settles the rest."""
    if not folder.is_dir():
        raise Refused("--side is not a folder")
    paths = sorted(folder.iterdir(), key=lambda p: p.name)
    if not paths:
        raise Refused("the folder holds no record")
    other = [p.name for p in paths if not (p.is_file() and p.suffix == ".json")]
    if other:
        raise Refused(f"not a side record: {other[0]}")
    records = [(path.name, read_record(path, suite)) for path in paths]
    runs = sorted({record["run_id"] for _, record in records})
    if len(runs) != 1:
        raise Refused(f"records of {len(runs)} runs in one folder: {', '.join(runs)}")
    finished: dict = {}
    for name, record in records:
        if "discarded" in record:
            continue
        key = (record["trial_no"], record["task_id"])
        if key in finished:
            raise Refused(f"two records of one attempt: {finished[key]} and {name}")
        finished[key] = name
    records.sort(key=lambda item: (item[1]["trial_no"], item[1]["task_id"], "discarded" not in item[1], item[0]))
    return [record for _, record in records]


def check_against_rows(records: list[dict], rows_path: Path) -> None:
    """The rows of the run, as pulled: the same run, and a record for every attempt that has a row."""
    rows = [json.loads(line) for line in rows_path.read_text(encoding="utf-8").splitlines() if line]
    if {row["run_id"] for row in rows} != {records[0]["run_id"]}:
        raise Refused(f"the records are not of the run of {rows_path.name}")
    held = {(r["task_id"], r["trial_no"]) for r in records if "discarded" not in r}
    missing = {(row["task_id"], row["trial_no"]) for row in rows} - held
    if missing:
        raise Refused(f"{len(missing)} attempts of {rows_path.name} have no record; download all of side/")


def build(side: Path, suite: str, results: Path) -> tuple[Path, list[dict], bool]:
    records = read_side(side, suite)
    rows_path = results / f"b20-{suite}.ndjson"
    checked = rows_path.is_file()
    if checked:
        check_against_rows(records, rows_path)
    out = results / "detail" / OUT_NAMES[suite]
    if out.exists():
        raise Refused(f"{out.name} is there already; a result file is never overwritten")
    out.parent.mkdir(parents=True, exist_ok=True)
    text = "".join(json.dumps(record, sort_keys=True) + "\n" for record in records)
    out.write_bytes(text.encode("utf-8"))
    return out, records, checked


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--side", required=True, type=Path, help="local copy of side/ of one run")
    parser.add_argument("--suite", choices=sorted(OUT_NAMES), default="agent-contrast")
    parser.add_argument("--results", type=Path, default=ROOT / "results")
    args = parser.parse_args(argv)
    try:
        out, records, checked = build(args.side, args.suite, args.results)
    except Refused as error:
        print(f"refused: {error}", file=sys.stderr)
        return 2
    discarded = sum("discarded" in record for record in records)
    print(f"written: {out.name}; run_id {records[0]['run_id']}; {len(records) - discarded} finished and "
          f"{discarded} discarded records; "
          + ("checked against the rows of the run" if checked else "NOT checked against rows (none pulled)"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
