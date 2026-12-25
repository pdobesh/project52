"""Save the score of the holdout from the downloaded log of holdout-score.yml, byte for byte. No AWS, no labels.

    python -m holdout.save_score <job log> [--out results/holdout-score-v1.json]

Run from brief-18/. The log holds the file and its SHA-256. Only a block with exactly that hash is written, so the
committed file is the one the job made, or there is none. An existing file with other bytes is never overwritten.
"""

import argparse
import hashlib
import re
import sys
from pathlib import Path

OUT = Path(__file__).resolve().parents[1] / "results" / "holdout-score-v1.json"
STAMP = re.compile(r"^(?:[^\t]*\t)*\ufeff?(?:\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d+Z )?")
PUBLISHED = re.compile(r"holdout: stage=publish status=done sha256=([0-9a-f]{64})")


def extract(log: str) -> bytes:
    """The one JSON block of the log whose hash the job printed. ValueError without one."""
    lines = [STAMP.sub("", line, count=1) for line in log.splitlines()]
    hashes = {match[1] for line in lines if (match := PUBLISHED.search(line))}
    if len(hashes) != 1:
        raise ValueError("the log does not name exactly one published score")
    wanted, start = hashes.pop(), None
    for number, line in enumerate(lines):
        if line == "{":
            start = number
        elif line == "}" and start is not None:
            body = ("\n".join(lines[start:number + 1]) + "\n").encode("utf-8")
            if hashlib.sha256(body).hexdigest() == wanted:
                return body
            start = None
    raise ValueError("no block of the log has the printed hash")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("log", type=Path)
    parser.add_argument("--out", type=Path, default=OUT)
    args = parser.parse_args(argv)
    try:
        body = extract(args.log.read_text(encoding="utf-8"))
        if args.out.exists() and args.out.read_bytes() != body:
            raise ValueError("the score file exists with other content")
    except (OSError, ValueError) as error:
        print(f"save_score: nothing written: {error}", file=sys.stderr)
        return 1
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_bytes(body)
    print(hashlib.sha256(body).hexdigest())
    return 0


if __name__ == "__main__":
    sys.exit(main())
