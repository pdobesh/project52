"""Command line of the simulation study. Run it in brief-16/."""

import os

# Before numpy: one thread per process, so that shards do not compete for cores and memory.
for _name in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ[_name] = "1"

import argparse
import sys
import time

import numpy as np

from labsim.core import read_ndjson, write_ndjson

from .grid import BLOCK_RUNS, RUNS, cells_of, simulate_block
from .methods import score_block
from .rule import check
from .runner import check_commit, code_sha256, merge, run_cell, run_shard
from .table import markdown


def report(rows, grid):
    errors, notes = check(rows, grid)
    for text in notes:
        print("note:", text)
    for text in errors:
        print("ERROR:", text)
    print(f"check of the {grid} grid: {len(rows)} rows, {len(errors)} errors, {len(notes)} notes")
    return 1 if errors else 0


def small(args):
    commit = None if args.commit is None else check_commit(args.commit)
    stamp = {"grid": "small", "commit": commit, "code_sha256": code_sha256()}
    began = time.perf_counter()
    rows = [row for cell in cells_of("small") for row in run_cell(cell, RUNS["small"], stamp)]
    seconds = time.perf_counter() - began
    rows.sort(key=lambda row: (row["cell_id"], row["method"]))
    print(markdown(rows))
    print(f"small grid: {seconds:.1f} s")
    if args.out:
        write_ndjson(args.out, rows)
    return report(rows, "small")


def _seconds(cell):
    """Seconds of one block. The outcomes are discarded."""
    began = time.perf_counter()
    score_block(cell, simulate_block(cell, 0, BLOCK_RUNS))
    return time.perf_counter() - began


def estimate(args):
    small_cells, full = cells_of("small"), cells_of("full")
    score_block(small_cells[0], simulate_block(small_cells[0], 0, 100))  # fills the caches
    blocks = RUNS["full"] / BLOCK_RUNS
    size = [cell.tasks * cell.trials for cell in small_cells]
    slope, start = np.polyfit(size, [_seconds(cell) for cell in small_cells], 1)
    fits = {"small grid, line through tasks x trials":
            sum(max(0.0, start + slope * c.tasks * c.trials) for c in full) * blocks}
    if args.shapes:
        # One block for each number of tasks and trials, at a middle and at a high rate.
        shapes, total = {}, 0.0
        for cell in full:
            key = (cell.tasks, cell.trials, cell.rate >= 85)
            if key not in shapes:
                shapes[key] = _seconds(cell)
            total += shapes[key] * blocks
        fits[f"one block for each of {len(shapes)} shapes"] = total
    for name, seconds in fits.items():
        print(f"{name}: full grid of {len(full)} cells {seconds / 3600:.2f} h with 1 process, "
              f"{seconds / 6 / 3600:.2f} h with 6 if they do not slow each other down")
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(prog="python -m sim", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    sub = commands.add_parser("small", help="run and check the small grid")
    sub.add_argument("--out", help="also write the rows to this file")
    sub.add_argument("--commit")
    sub = commands.add_parser("run", help="run one shard of the full grid; the same command resumes it")
    sub.add_argument("--shard", required=True, help="for example 1/6")
    sub.add_argument("--commit", required=True)
    sub.add_argument("--dir", required=True, help="folder of the shard files, outside Git")
    sub = commands.add_parser("merge", help="join all shards of the full grid into one sorted file")
    sub.add_argument("shards", nargs="+")
    sub.add_argument("--out", required=True)
    sub = commands.add_parser("check", help="check a result file")
    sub.add_argument("file")
    sub.add_argument("--grid", choices=tuple(RUNS), default="full")
    sub = commands.add_parser("table", help="print the README table of a result file")
    sub.add_argument("file")
    sub = commands.add_parser("estimate", help="time estimate of the full grid; writes no result")
    sub.add_argument("--shapes", action="store_true", help="also time one block for each cell size")
    args = parser.parse_args(argv)

    if args.command == "small":
        return small(args)
    if args.command == "estimate":
        return estimate(args)
    if args.command == "run":
        shard, shards = map(int, args.shard.split("/"))
        run_shard("full", shard, shards, args.dir, args.commit, log=lambda text: print(text, flush=True))
        return 0
    if args.command == "merge":
        return report(merge(args.shards, "full", args.out), "full")
    if args.command == "check":
        return report(read_ndjson(args.file), args.grid)
    print(markdown(read_ndjson(args.file)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
