"""Appends the llm arm of the scoreboard run to the handover predictions (plan step 14a). No AWS.

    python tools/append_llm_predictions.py [--handover handover/predictions-v1.ndjson]
        [--llm results/detail/b17-scoreboard.predictions.ndjson]

Both files are predictions-v1 (ds-interfaces-v1.md section 5). Every check runs before the write; one
finding and the handover file stays as it was. No field beyond the schema is accepted, so no prompt or
response text gets in. Reads no labels. A message names the line and the field, never the value.
"""
import argparse
import json
import os
import re
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.extend([str(ROOT), str(ROOT / "plan"), str(ROOT / "tools")])

import planfile  # noqa: E402

from b17_rules.classes import CLASSES  # noqa: E402
from mask_evidence import mask  # noqa: E402

HANDOVER = "handover/predictions-v1.ndjson"
LLM = "results/detail/b17-scoreboard.predictions.ndjson"
TASKSET_ID, SPLIT = "triage-llm-v1", "test"


class Refused(Exception):
    pass


def _text(value):
    return isinstance(value, str) and 0 < len(value) <= 128 and "\n" not in value


def _hash(value):
    return isinstance(value, str) and re.fullmatch(r"[0-9a-f]{64}", value) is not None


def _probability(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and 0 <= value <= 1


def _or_null(check):
    return lambda value: value is None or check(value)


FIELDS = {
    "taskset_sha256": _hash,
    "task_id": _text,
    "split": _text,
    "arm": lambda v: v in ("majority", "rules", "model", "llm"),
    "model_id": _text,
    "artefact_sha256": _or_null(_hash),
    "config_hash": _or_null(_text),
    "trial_no": lambda v: isinstance(v, int) and not isinstance(v, bool) and v >= 1,
    "pred": lambda v: v == "abstain" or v in CLASSES,
    "p": _or_null(lambda v: isinstance(v, list) and len(v) == len(CLASSES) and all(map(_probability, v))),
    "p_max": _or_null(_probability),
    "run_id": _text,
}


def _no_duplicates(pairs):
    if len(dict(pairs)) != len(pairs):
        raise ValueError("a field twice")
    return dict(pairs)


def _no_constant(_name):
    raise ValueError("NaN or infinity")


def read(path):
    """(bytes, rows) of a predictions-v1 file whose every line fits the schema."""
    if not path.is_file():
        raise Refused(f"{path.name} is missing")
    data = path.read_bytes()
    if not data.endswith(b"\n") or b"\r" in data:
        raise Refused(f"{path.name}: empty, or lines do not end with LF")
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        raise Refused(f"{path.name}: not UTF-8") from None
    if mask(text) != text:
        raise Refused(f"{path.name}: holds an account number")
    rows = []
    for number, line in enumerate(text[:-1].split("\n"), start=1):
        where = f"{path.name}, line {number}"
        try:
            row = json.loads(line, object_pairs_hook=_no_duplicates, parse_constant=_no_constant)
        except ValueError:
            raise Refused(f"{where}: not one JSON object") from None
        if not isinstance(row, dict) or set(row) != set(FIELDS):
            raise Refused(f"{where}: the fields are not those of predictions-v1")
        for name, check in FIELDS.items():
            if not check(row[name]):
                raise Refused(f"{where}: wrong value in {name}")
        rows.append(row)
    return data, rows


def check(base, new, taskset_sha256, config_hash, model_id, trials):
    """`base` are the rows already handed over, `new` the llm rows to append."""
    if any(r["arm"] == "llm" for r in base):
        raise Refused("the handover file already has llm rows")
    keys = [(r["taskset_sha256"], r["task_id"], r["arm"], r["trial_no"]) for r in base]
    if len(set(keys)) != len(keys):
        raise Refused("the handover file has a row twice")
    if len({r["run_id"] for r in base}) != 1:
        raise Refused("the handover file mixes runs")
    artefacts = {r["artefact_sha256"] for r in base if r["arm"] == "model"}
    if len(artefacts) != 1 or None in artefacts:
        raise Refused("the model rows of the handover file do not name one artefact")
    tasks = {r["task_id"] for r in base
             if r["arm"] == "model" and r["taskset_sha256"] == taskset_sha256 and r["split"] == SPLIT}
    if not tasks:
        raise Refused(f"the handover file has no model rows for {SPLIT} of {TASKSET_ID}")

    wanted = {"arm": "llm", "taskset_sha256": taskset_sha256, "split": SPLIT, "model_id": model_id,
              "artefact_sha256": None, "config_hash": config_hash, "p": None, "p_max": None}
    seen = set()
    for number, row in enumerate(new, start=1):
        for name, value in wanted.items():
            if row[name] != value:
                raise Refused(f"llm line {number}: unexpected {name}")
        if row["task_id"] not in tasks:
            raise Refused(f"llm line {number}: task_id is not in {SPLIT} of {TASKSET_ID}")
        if row["trial_no"] > trials:
            raise Refused(f"llm line {number}: trial_no is above the {trials} trials of the plan")
        key = (row["task_id"], row["trial_no"])
        if key in seen:
            raise Refused(f"llm line {number}: the same task and trial twice")
        seen.add(key)
    if len({r["run_id"] for r in new}) != 1:
        raise Refused("the llm rows mix runs")
    if len(seen) != len(tasks) * trials:
        raise Refused(f"{len(seen)} llm rows, {len(tasks) * trials} expected: the run is not complete")


def write_atomic(path, data):
    handle, temporary = tempfile.mkstemp(dir=path.parent, prefix=path.name, suffix=".part")
    try:
        with os.fdopen(handle, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def locked(root, name, *keys):
    path = root / name
    if not path.is_file():
        raise Refused(f"{name} is missing")
    value = json.loads(path.read_text(encoding="utf-8"))
    for key in keys:
        value = value.get(key) if isinstance(value, dict) else None
    if not value:
        raise Refused(f"{name} has no {'/'.join(keys)}")
    return value


def main(argv=None, root=ROOT):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--handover", type=Path, default=root / HANDOVER)
    parser.add_argument("--llm", type=Path, default=root / LLM)
    args = parser.parse_args(argv)
    try:
        plan = planfile.load_plan()
        taskset_sha256 = locked(root, "config/tasksets.lock.json", TASKSET_ID, "taskset_sha256")
        config_hash = locked(root, "evals/prompt-lock.json", "config_hash")
        base_bytes, base = read(args.handover)
        new_bytes, new = read(args.llm)
        check(base, new, taskset_sha256, config_hash,
              plan["nova_lite"]["model_id"], plan["scoreboard"]["trials"])
        write_atomic(args.handover, base_bytes + new_bytes)
    except (Refused, OSError, ValueError) as error:
        print(mask(f"append_llm_predictions: {type(error).__name__}: {error}"), file=sys.stderr)
        return 1
    print(f"appended {len(new)} llm rows to {args.handover.name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
