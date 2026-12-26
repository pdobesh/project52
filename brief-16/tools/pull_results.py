#!/usr/bin/env python3
"""Copy result lines from the bucket rl-ds-runs into brief-NN/results/. The owner runs it:

    cd /mnt/c/pokusy/project52
    WSLENV=AWS_PROFILE AWS_PROFILE=rl-ds-operator \\
      .venv/Scripts/python.exe brief-16/tools/pull_results.py runs/brief-16/<run_id>/

Other prefixes: release-log/<run_id>/, drill/<drill_run_id>/result/, sandbox-drills/<run_id>/. Of these, several
prefixes of one kind may be given: their lines are joined, for example one line per drill run; give all drills of one
result file in one call. A live run is always pulled alone. Of a drill only result/ is read, never batches/ or labels/.

Per suite it writes
    results/<suite_id>.ndjson                      eval-result-v1
    results/<suite_id>.source.json                 run IDs and SHA-256 of what was read
    results/detail/<suite_id>.predictions.ndjson   predictions-v1, if there are any
    results/detail/live-detail-v1.ndjson           drills only: one line per drill, from its live-detail-v1.ndjson
Of sandbox-drills/ the files drills-local.ndjson and drills-lambda.ndjson hold drill-result/v1, checked against
brief-20/contracts/; each goes to results/detail/<name>.ndjson with <name>.source.json.
and for a probe its fixtures: handover/b<NN>-probe/<name>.json.

The bytes of a line never change, also on Windows. Every check runs before the first file is written; one finding
and nothing is written. An existing file with other bytes is never overwritten.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))

from evalqueue.base import REGION, mask, private_text  # noqa: E402

ROOT = HERE.parent
STAMP = r"[0-9]{8}T[0-9]{6}Z-[0-9a-f]{8}"
# Prefix -> brief that owns the results. A live run names its brief itself.
PREFIXES = [
    (re.compile(rf"runs/brief-(?P<brief>16|17|18|20)/(?P<run>b(?P=brief)-{STAMP})/"), None),
    (re.compile(rf"release-log/(?P<run>b17-{STAMP})/"), "17"),
    (re.compile(rf"drill/(?P<run>dr-{STAMP})/result/"), "19"),
    (re.compile(rf"sandbox-drills/(?P<run>b20-{STAMP})/"), "20"),
]
SUITE = re.compile(r"b(?:16|17|18|19|20)-[a-z][a-z0-9-]{0,40}")
# The details of a drill (Brief 19): not result lines. There is no schema file for them, so these are the field
# names of brief-19/docs/plan/steps-12-15.md ("live-detail-v1"); any other name is refused.
DRILL_DETAIL = "live-detail-v1.ndjson"
DETAIL_ALERTS = ("alerts_live", "alerts_offline")
ALERT_FIELDS = frozenset(("monitor", "batch", "channel"))
DETAIL_FIELDS = frozenset((
    "drill_run_id", "run_id", "position", "stream_id", "mode", "git_commit", "index_written_at",
    "result_seen_at", "wait_s", "status", "reason", "package_sha256", "n_batches", "max_stat_diff",
    "mismatch", "error_code", *DETAIL_ALERTS,
))  # fmt: skip
# The drill lines of Brief 20 (drill-result/v1): file name under sandbox-drills/<run_id>/ -> backend of its lines.
SANDBOX_FILES = {"drills-local.ndjson": "local", "drills-lambda.ndjson": "lambda"}
SANDBOX_SCHEMA = "brief-20/contracts/drill-result-v1.schema.json"


class Finding(Exception):
    pass


class S3Store:
    """Objects of the bucket rl-ds-runs. The account ID comes from the profile and is never printed."""

    def __init__(self):
        import boto3

        self.account = boto3.client("sts", region_name=REGION).get_caller_identity()["Account"]
        self.bucket = f"rl-ds-runs-{self.account}-{REGION}"
        self.s3 = boto3.client("s3", region_name=REGION)

    def read_all(self, prefix: str) -> dict[str, bytes]:
        found = {}
        for page in self.s3.get_paginator("list_objects_v2").paginate(Bucket=self.bucket, Prefix=prefix):
            for item in page.get("Contents", []):
                body = self.s3.get_object(Bucket=self.bucket, Key=item["Key"])["Body"].read()
                found[item["Key"]] = body
        return found


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def validators() -> dict:
    from jsonschema import Draft202012Validator

    folder = HERE / "contracts"
    return {
        name: Draft202012Validator(json.loads((folder / f"{name}.schema.json").read_text(encoding="utf-8")))
        for name in ("eval-result-v1", "predictions-v1")
    }


def _no_duplicates(pairs):
    if len({name for name, _ in pairs}) != len(pairs):
        raise ValueError("a field twice")
    return dict(pairs)


def _no_constant(_name):
    raise ValueError("NaN or infinity")


# What a result or detail file of this lab never holds, and what would be published with it.
PERSONAL = (
    ("an e-mail address", re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+\.[A-Za-z]{2,}")),
    ("an IP address", re.compile(r"(?<![\w.])(?:(?:25[0-5]|2[0-4]\d|1?\d?\d)\.){3}(?:25[0-5]|2[0-4]\d|1?\d?\d)(?![\w.])")),
    ("an access key ID", re.compile(r"(?<![A-Z0-9])(?:AKIA|ASIA)[A-Z0-9]{16}(?![A-Z0-9])")),
)


def check_private(name: str, data: bytes, account: str | None) -> str:
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        raise Finding(f"{name}: not UTF-8") from None
    if private_text(text) or (account and account in text):
        raise Finding(f"{name}: holds an account ID or an ARN")
    for what, pattern in PERSONAL:
        if pattern.search(text):
            raise Finding(f"{name}: holds {what}")
    return text


def read_lines(objects: dict[str, bytes], account: str | None):
    """(object name, raw line, row) in the order of the object names."""
    for name in sorted(objects):
        if not name.endswith(".ndjson"):
            continue
        data = objects[name]
        check_private(name, data, account)
        if not data:
            continue
        if b"\r" in data or not data.endswith(b"\n"):
            raise Finding(f"{name}: lines must end with LF")
        for number, line in enumerate(data[:-1].split(b"\n"), start=1):
            try:
                row = json.loads(line, object_pairs_hook=_no_duplicates, parse_constant=_no_constant)
            except ValueError:
                raise Finding(f"{name}, line {number}: not one JSON object") from None
            if not isinstance(row, dict):
                raise Finding(f"{name}, line {number}: not one JSON object")
            yield f"{name}, line {number}", line + b"\n", row


def check_schema(where: str, row: dict, validator) -> None:
    error = next(iter(validator.iter_errors(row)), None)
    if error is not None:
        # The message of jsonschema shows the value, so only the field and the rule are named.
        field = "/".join(map(str, error.absolute_path)) or "fields"
        raise Finding(f"{where}: does not fit the schema ({field}: {error.validator})")


def collect(objects: dict[str, bytes], brief: str, account: str | None = None) -> dict[str, dict]:
    """Checked lines per suite: {suite_id: {"rows": bytes, "predictions": bytes, "plan_sha256": ...}}.

    The keys of `objects` are whole object keys, so the folder of a line says which run it must belong to.
    """
    schema = validators()
    suites, predictions, seen, run_of_folder = {}, [], set(), {}
    results = {key: body for key, body in objects.items() if not is_drill_detail(key) and not is_sandbox_drill(key)}
    for where, line, row in read_lines(results, account):
        kind = "predictions-v1" if "pred" in row else "eval-result-v1"
        check_schema(where, row, schema[kind])
        prefix, folder_run = folder_of(where)
        if folder_run.startswith("dr-"):
            # A drill folder is named after the drill; its lines carry the run ID of the job, one per folder.
            folder_run = run_of_folder.setdefault(prefix, row["run_id"])
        if row["run_id"] != folder_run:
            raise Finding(f"{where}: run_id is not that of the prefix")
        # A prediction names no suite; a run with predictions has exactly one, checked below.
        key = (kind, row.get("suite_id"), row["task_id"], row["arm"], row["trial_no"])
        if key in seen:
            raise Finding(f"{where}: the same suite, task, arm and trial twice")
        seen.add(key)
        if kind == "predictions-v1":
            predictions.append(line)
            continue
        if not SUITE.fullmatch(row["suite_id"]) or row["suite_id"][1:3] != brief:
            raise Finding(f"{where}: suite_id does not belong to brief-{brief}")
        suite = suites.setdefault(
            row["suite_id"], {"lines": [], "plan_sha256": row["plan_sha256"], "config_hashes": set(), "run_ids": set()}
        )
        if suite["plan_sha256"] != row["plan_sha256"]:
            raise Finding(f"{where}: another plan_sha256 than the lines before")
        suite["config_hashes"].add(row["config_hash"])
        suite["run_ids"].add(row["run_id"])
        suite["lines"].append(line)
    if predictions and len(suites) != 1:
        raise Finding("predictions need exactly one suite in the run")
    for suite in suites.values():
        suite["predictions"] = predictions
    return suites


def is_drill_detail(key: str) -> bool:
    return key.startswith("drill/") and key.endswith("/" + DRILL_DETAIL)


def is_sandbox_drill(key: str) -> bool:
    return key.startswith("sandbox-drills/") and key.rsplit("/", 1)[1] in SANDBOX_FILES


def sandbox_drills(objects: dict[str, bytes], account: str | None = None) -> dict[str, dict]:
    """Checked drill-result/v1 lines per file name: {name: {"lines": [...], "run_ids": set, "keys": [...]}}."""
    chosen = {key: body for key, body in objects.items() if is_sandbox_drill(key)}
    if not chosen:
        return {}
    from jsonschema import Draft202012Validator

    validator = Draft202012Validator(json.loads((ROOT / SANDBOX_SCHEMA).read_text(encoding="utf-8")))
    files, run_of_object, seen = {}, {}, set()
    for where, line, row in read_lines(chosen, account):
        check_schema(where, row, validator)
        key = where.rsplit(", line ", 1)[0]
        _, folder_run, name = key.split("/", 2)
        if row["backend"] != SANDBOX_FILES[name]:
            raise Finding(f"{where}: backend does not fit the file name")
        # The folder is named after the run of the job with the role; the job without it has a run ID of its own.
        run = folder_run if row["backend"] == "lambda" else run_of_object.setdefault(key, row["run_id"])
        if row["run_id"] != run:
            raise Finding(f"{where}: run_id is not that of the prefix or of the lines before")
        if (name, row["run_id"], row["drill_no"]) in seen:
            raise Finding(f"{where}: the same run and drill twice")
        seen.add((name, row["run_id"], row["drill_no"]))
        entry = files.setdefault(name, {"lines": [], "run_ids": set(), "keys": set()})
        entry["lines"].append(line)
        entry["run_ids"].add(row["run_id"])
        entry["keys"].add(key)
    return files


def check_detail(where: str, row: dict) -> None:
    """Only listed names, and no object or list where a single value belongs."""

    def single(value):
        return value is None or isinstance(value, (str, int, float))

    for name, value in row.items():
        if name not in DETAIL_FIELDS:
            raise Finding(f"{where}: a detail field that is not listed")
        if name in DETAIL_ALERTS:
            fits = isinstance(value, list) and all(
                isinstance(item, dict) and set(item) <= ALERT_FIELDS and all(map(single, item.values()))
                for item in value
            )
        elif name == "mismatch":
            fits = isinstance(value, list) and all(isinstance(item, str) for item in value)
        else:
            fits = single(value)
        if not fits:
            raise Finding(f"{where}: {name} has another shape than listed")


def drill_details(objects: dict[str, bytes], suites: dict, account: str | None = None) -> list[bytes]:
    """The detail lines of drills, each checked against the folder and the run of its result line."""
    run_of_drill = {}
    for suite in suites.values():
        for line in suite["lines"]:
            row = json.loads(line)
            run_of_drill[row["task_id"]] = row["run_id"]
    details, seen = [], set()
    chosen = {key: body for key, body in objects.items() if is_drill_detail(key)}
    for where, line, row in read_lines(chosen, account):
        check_detail(where, row)
        drill = where.split("/")[1]
        if drill in seen or row.get("drill_run_id") != drill or row.get("run_id") != run_of_drill.get(drill, ""):
            raise Finding(f"{where}: not the one detail line of the result of this drill")
        seen.add(drill)
        details.append(line)
    return details


def folder_of(key: str) -> tuple[str, str]:
    """(prefix, ID in the prefix) of an object key."""
    for pattern, _ in PREFIXES:
        match = pattern.match(key)
        if match:
            return match[0], match["run"]
    raise Finding("an object outside the known prefixes")


def check_header(header: dict, suites: dict) -> None:
    """run.json of a live run must name the suite and the plan of its lines."""
    for suite_id, suite in suites.items():
        if header.get("suite_id") != suite_id or header.get("plan_sha256") != suite["plan_sha256"]:
            raise Finding("run.json names another suite or plan_sha256 than the lines")


def plan_files(objects, prefixes: list[str], brief: str, account=None, partial=False) -> dict[str, bytes]:
    """Path below the repository -> bytes. Raises Finding; writes nothing."""
    for prefix in prefixes:
        if not any(key.startswith(prefix) for key in objects):
            raise Finding("nothing under this prefix")
    live = prefixes[0].startswith("runs/")
    finished = not live or prefixes[0] + "finished.json" in objects
    if not finished and not partial:
        raise Finding("the run is not finished: resume it, or use --partial to keep what a failed run measured")
    header = {}
    if live:
        if prefixes[0] + "run.json" not in objects:
            raise Finding("run.json is missing")
        header = json.loads(objects[prefixes[0] + "run.json"])
    suites = collect(objects, brief, account)
    if live:
        check_header(header, suites)
    details = drill_details(objects, suites, account) if prefixes[0].startswith("drill/") else []
    sums = "".join(f"{sha256(objects[key])}  {key}\n" for key in sorted(objects) if key.endswith(".ndjson"))
    files = {}
    base = f"brief-{brief}"
    for suite_id, suite in suites.items():
        rows, predictions = b"".join(suite["lines"]), b"".join(suite["predictions"])
        source = {
            "suite_id": suite_id,
            "run_ids": sorted(suite["run_ids"]),
            "prefixes": sorted(prefixes),
            "finished": finished,
            "plan_sha256": suite["plan_sha256"],
            "config_hashes": sorted(suite["config_hashes"], key=str),
            "rows": len(suite["lines"]),
            "rows_sha256": sha256(rows),
            # Hash over the lines "<sha256>  <object key>", as sha256sum prints them.
            "objects": sums.count("\n"),
            "objects_sha256": sha256(sums.encode()),
        }
        files[f"{base}/results/{suite_id}.ndjson"] = rows
        if predictions:
            files[f"{base}/results/detail/{suite_id}.predictions.ndjson"] = predictions
            source.update(predictions=len(suite["predictions"]), predictions_sha256=sha256(predictions))
        if details:
            files[f"{base}/results/detail/{DRILL_DETAIL}"] = b"".join(details)
            source.update(details=len(details), details_sha256=sha256(b"".join(details)))
        files[f"{base}/results/{suite_id}.source.json"] = (
            json.dumps(source, sort_keys=True, indent=2) + "\n"
        ).encode()
    if live:
        files.update(probe_files(objects, prefixes[0] + "detail/", header, brief, account))
    if prefixes[0].startswith("sandbox-drills/"):
        for name, entry in sandbox_drills(objects, account).items():
            rows = b"".join(entry["lines"])
            read = "".join(f"{sha256(objects[key])}  {key}\n" for key in sorted(entry["keys"]))
            source = {
                "schema_file": SANDBOX_SCHEMA,
                "run_ids": sorted(entry["run_ids"]),
                "prefixes": sorted(prefixes),
                "rows": len(entry["lines"]),
                "rows_sha256": sha256(rows),
                "objects": len(entry["keys"]),
                "objects_sha256": sha256(read.encode()),
            }
            files[f"{base}/results/detail/{name}"] = rows
            files[f"{base}/results/detail/{name.removesuffix('.ndjson')}.source.json"] = (
                json.dumps(source, sort_keys=True, indent=2) + "\n"
            ).encode()
    if not files:
        raise Finding("no result lines under this prefix")
    return files


def probe_files(objects, folder: str, header: dict, brief: str, account) -> dict[str, bytes]:
    files = {}
    for key in sorted(objects):
        if not key.startswith(folder):
            continue
        if header.get("suite_id") != f"b{brief}-probe":
            raise Finding("only a probe has details")
        name = key[len(folder) :]
        if not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,60}\.json", name):
            raise Finding("a detail has an unexpected name")
        check_private(key, objects[key], account)
        files[f"brief-{brief}/handover/b{brief}-probe/{name}"] = objects[key]
    return files


def write_files(files: dict[str, bytes], root: Path) -> None:
    different = [name for name, data in files.items() if (root / name).exists() and (root / name).read_bytes() != data]
    if different:
        raise Finding(f"exists with other content, not overwritten: {', '.join(sorted(different))}")
    for name, data in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        # Bytes, never text mode: Windows would write CRLF and the hash would differ.
        temporary = path.with_name(path.name + ".part")
        temporary.write_bytes(data)
        os.replace(temporary, path)
        if sha256(path.read_bytes()) != sha256(data):
            raise Finding(f"{name}: the written file differs from the source")


def owner_of(prefixes: list[str]) -> str:
    """Brief whose folder gets the results; checks the prefixes."""
    owners = set()
    for prefix in prefixes:
        for pattern, owner in PREFIXES:
            match = pattern.fullmatch(prefix)
            if match:
                owners.add((prefix.split("/")[0], owner or match["brief"]))
                break
        else:
            raise Finding("a prefix must be one of the forms in the help text, with a slash at the end")
    if len(owners) != 1 or len(set(prefixes)) != len(prefixes):
        raise Finding("all prefixes must be different and of one kind")
    kind, brief = owners.pop()
    if kind == "runs" and len(prefixes) > 1:
        raise Finding("a live run is pulled alone")
    return brief


def pull(prefixes: list[str], store, root: Path = ROOT, partial: bool = False) -> dict[str, bytes]:
    brief = owner_of(prefixes)
    objects = {}
    for prefix in prefixes:
        objects.update(store.read_all(prefix))
    files = plan_files(objects, prefixes, brief, getattr(store, "account", None), partial)
    write_files(files, root)
    return files


def main(argv=None, store=None, root: Path = ROOT) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("prefix", nargs="+")
    parser.add_argument("--partial", action="store_true", help="also take a run that did not finish")
    args = parser.parse_args(argv)
    try:
        files = pull(args.prefix, store or S3Store(), root, args.partial)
    except Finding as finding:
        print(f"pull_results: refused: {mask(str(finding))}", file=sys.stderr)
        return 1
    except Exception as error:
        print(f"pull_results: {type(error).__name__}: {mask(str(error))}", file=sys.stderr)
        return 1
    for name in sorted(files):
        print(f"{sha256(files[name])}  {name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
