"""Write the custody record of the holdout from what the live checks printed. No AWS, no labels.

    python -m holdout.custody --second-start <log of the refused start> --denied <file> --denied <file> \
        --scan <file or folder> ... [--score results/holdout-score-v1.json]

Run from brief-18/. Each `--denied` file is the saved output of holdout.check_denied_read, one per role. `--scan`
takes the downloaded logs and summaries of both starts; the score file and the log of the second start are always
scanned. A check that failed is recorded as it is, and the exit code is then 1. Without the evidence of one of the
checks nothing is written (exit code 2).
"""

import argparse
import hashlib
import json
import sys
from pathlib import Path

from holdout.check_denied_read import ROLES, exit_code
from holdout.leak_scan import scan
from holdout.score import Paths

OUT = Path(__file__).resolve().parents[1] / "results" / "detail" / "holdout-custody-v1.json"
SCORE = Path(__file__).resolve().parents[1] / "results" / "holdout-score-v1.json"
REFUSAL = "holdout: stage=claim status=refused code=already_read labels_read=0"
READS = ("current_version", "named_version")


def denied_reads(paths) -> list[dict]:
    """One entry per role, taken from the JSON line of the check. Other lines are ignored."""
    found = {}
    for path in paths:
        for line in Path(path).read_text(encoding="utf-8").splitlines():
            if not line.startswith("{"):
                continue
            row = json.loads(line)
            if row["role"] not in ROLES or row["role"] in found:
                raise ValueError("an unknown role, or one role twice")
            found[row["role"]] = {"role": row["role"], **{name: row[name] for name in READS}}
    if found.keys() != set(ROLES):
        raise ValueError("the denied read is needed for both roles")
    return [found[role] for role in ROLES]


def main(argv=None, paths: Paths = Paths()) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--second-start", type=Path, required=True)
    parser.add_argument("--denied", type=Path, action="append", required=True)
    parser.add_argument("--scan", type=Path, nargs="+", required=True)
    parser.add_argument("--score", type=Path, default=SCORE)
    parser.add_argument("--out", type=Path, default=OUT)
    args = parser.parse_args(argv)
    try:
        score = args.score.read_bytes()
        second = args.second_start.read_bytes()
        reads = denied_reads(args.denied)
        files, found = scan([args.score, args.second_start, *args.scan], paths)
        record = {
            "schema": "b18-holdout-custody/v1", "synthetic": True, "source": "measured",
            "artefact_sha256": json.loads(score)["artefact_sha256"],
            "score_sha256": hashlib.sha256(score).hexdigest(),
            "second_start": {
                "refused": REFUSAL in second.decode("utf-8", errors="replace"),
                "log_sha256": hashlib.sha256(second).hexdigest(),
            },
            "denied_reads": reads,
            # Kinds only: a file name from a download may hold a user path.
            "leak_scan": {"files": files, "findings": sorted(kind for _, kind in found)},
        }
    except (OSError, LookupError, ValueError) as error:
        print(f"custody: nothing written: {type(error).__name__}", file=sys.stderr)
        return 2
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_bytes((json.dumps(record, indent=2, sort_keys=True) + "\n").encode("utf-8"))
    held = record["second_start"]["refused"] and not found and all(exit_code(
        {name: read[name] for name in READS}) == 0 for read in reads)
    print("custody: all checks held" if held else "custody: a check did not hold, see the file")
    return 0 if held else 1


if __name__ == "__main__":
    sys.exit(main())
