"""Draws the golden list (plan step 12): 200 of the 1,000 calibration tasks, by ID only.

    python -m b17_release.golden <taskset folder of triage-v1> --out <file>

It reads the task lines and no label file. The IDs are sorted before the draw, so the order of the
input does not matter, and written in sorted order.
"""
import argparse
import json
import sys
from pathlib import Path

from .drill import seed_for

POOL, SIZE = 1000, 200
SEED_PATH = ("triage", "triage-v1", "golden", "0")


def draw(task_ids):
    import numpy

    pool = sorted(task_ids)
    if len(pool) != POOL or len(set(pool)) != POOL:
        raise ValueError(f"the draw needs {POOL} different calibration task IDs, got {len(pool)}")
    generator = numpy.random.Generator(numpy.random.PCG64(seed_for(20270101, *SEED_PATH)))
    return sorted(pool[int(i)] for i in generator.choice(POOL, SIZE, replace=False))


def calibration_ids(taskset_dir):
    lines = (Path(taskset_dir) / "tasks.ndjson").read_text(encoding="utf-8").splitlines()
    tasks = (json.loads(line) for line in lines if line.strip())
    return [task["task_id"] for task in tasks if task["split"] == "calibration"]


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("taskset", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    ids = draw(calibration_ids(args.taskset))
    args.out.write_text("".join(i + "\n" for i in ids), encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
