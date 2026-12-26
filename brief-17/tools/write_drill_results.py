"""Writes the result files of the drill from a downloaded copy of the release log. No AWS.

    python tools/write_drill_results.py <release-log/run_id folder> ... [--release <folder>]
    python tools/write_drill_results.py --stopped <folder of a drill that did not finish>

Give every run folder of one drill set (a resumed drill has several). --release names the folder of
the release run that was promoted. Writes under results/:
    b17-drill.ndjson           the eval-result-v1 lines, the same bytes as pull_results.py writes
    detail/b17-drill.json      where each run stopped, the alarm, the times
    detail/b17-rebuild.json    from rebuild.json of the first run folder
    detail/b17-release.json    with --release: the released version, which a drill starts from
    detail/b17-drill-stopped-<run_id>.json  with --stopped: a drill that stays in the README as stopped
An existing file with other bytes is never overwritten.
"""
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.extend([str(ROOT), str(ROOT / "tools")])

from mask_evidence import mask  # noqa: E402

RUNS = 16
FIELDS = ("drill_run_id", "fault", "stopped_at", "alarm", "seconds_to_alarm",
          "seconds_alarm_to_alias", "bad_version_requests")


class Refused(Exception):
    pass


def read(path):
    if not path.is_file():
        raise Refused(f"{path.name} is missing")
    data = path.read_bytes()
    text = data.decode("utf-8")
    if mask(text) != text or b"\r" in data:
        raise Refused(f"{path.name}: an account number or CRLF")
    return data


def as_json(value):
    return (json.dumps(value, sort_keys=True, indent=2) + "\n").encode("utf-8")


def drill_files(folders):
    lines, runs, headers = [], {}, []
    for folder in sorted(folders, key=lambda f: f.name):
        header = json.loads(read(folder / "drill.json"))
        if header["run_id"] != folder.name:
            raise Refused("a folder is not named after its run ID")
        headers.append(header)
        for path in sorted(folder.glob("dr-*.ndjson")):
            line = read(path)
            record = json.loads(read(path.with_suffix(".json")))
            detail = record["detail"]
            if json.loads(line) != record["result"] or record["result"]["run_id"] != folder.name:
                raise Refused(f"{path.name} does not match its record")
            if detail["index"] in runs:
                raise Refused("a run of the schedule has two results")
            runs[detail["index"]] = dict({key: detail[key] for key in FIELDS},
                                         by_function=detail.get("by_function"))
            lines.append(line)
    if len({h["drill_set"] for h in headers}) != 1:
        raise Refused("the folders belong to different drill sets")
    if sorted(runs) != list(range(RUNS)):
        raise Refused(f"{len(runs)} of {RUNS} runs have a result: the drill is not finished")
    detail = {"drill_set": headers[0]["drill_set"],
              "interrupted": [{"run_id": h["run_id"], "index": h["resume_from"]}
                              for h in headers if h["run_id"] != h["drill_set"]],
              "runs": [runs[i] for i in range(RUNS)]}
    first = next(f for f in folders if f.name == min(f.name for f in folders))
    summary = json.loads(read(first / "rebuild.json"))["summary"]
    return {"b17-drill.ndjson": b"".join(lines),
            "detail/b17-drill.json": as_json(detail),
            "detail/b17-rebuild.json": as_json({"equal": summary["canonical_sha256_agree"],
                                                "builds": summary["n"]})}


def stopped_file(folder):
    header = json.loads(read(folder / "drill.json"))
    if header["run_id"] != folder.name:
        raise Refused("a folder is not named after its run ID")
    lines = [json.loads(read(p)) for p in sorted(folder.glob("dr-*.ndjson"))]
    finished = len(lines)
    if finished >= RUNS:
        raise Refused("every run has a result: this drill finished")
    aborted = [json.loads(read(p)) for p in sorted(folder.glob("dr-*.aborted.json"))]
    record = {"run_id": folder.name, "finished": finished, "scheduled": RUNS,
              "wrong": sum(not line["is_correct"] for line in lines),
              "aborted": [{"index": a["index"], "error": a["error"]} for a in aborted]}
    return {f"detail/b17-drill-stopped-{folder.name}.json": as_json(record)}


def release_file(folder):
    record = json.loads(read(folder / "release.json"))
    if record.get("outcome") != "promoted":
        raise Refused("release.json is not of a promoted release")
    return {"detail/b17-release.json": as_json(record)}


def write(files, results):
    for name, data in files.items():
        if (results / name).exists() and (results / name).read_bytes() != data:
            raise Refused(f"{name} exists with other content")
    for name, data in files.items():
        (results / name).parent.mkdir(parents=True, exist_ok=True)
        (results / name).write_bytes(data)


def main(argv=None, results=ROOT / "results"):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("folders", nargs="*", type=Path)
    parser.add_argument("--release", type=Path)
    parser.add_argument("--stopped", type=Path, action="append", default=[])
    args = parser.parse_args(argv)
    try:
        if not args.folders and not args.release and not args.stopped:
            raise Refused("no folder given")
        files = drill_files(args.folders) if args.folders else {}
        if args.release:
            files.update(release_file(args.release))
        for folder in args.stopped:
            files.update(stopped_file(folder))
        write(files, results)
    except (Refused, OSError, ValueError, KeyError) as error:
        print(mask(f"write_drill_results: {type(error).__name__}: {error}"), file=sys.stderr)
        return 1
    print("\n".join(sorted(files)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
