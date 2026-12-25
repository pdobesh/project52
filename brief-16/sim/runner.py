"""Runs cells, writes shards that can be restarted, merges them."""

import hashlib
import os
import re
import time
from pathlib import Path

from labsim.core import dumps_line, read_ndjson, write_ndjson

from .grid import BLOCK_RUNS, RUNS, cells_of, simulate_block
from .methods import METHODS, score_block
from .rule import RANGES, held_k, in_range, mc_error_points, status

SCHEMA = "sim-result/v1"
BRIEF = Path(__file__).resolve().parents[1]
CODE = (
    "sim/grid.py", "sim/methods.py", "sim/rule.py", "sim/runner.py", "labsim/core.py", "labsim/evalruns.py",
    "evalstats/pairs.py", "evalstats/rates.py", "evalstats/stopping.py",
)


def code_sha256():
    """Hash of the code that decides the counts, so that shards of two versions are never mixed."""
    digest = hashlib.sha256()
    for name in CODE:
        digest.update(name.encode() + b"\0" + (BRIEF / name).read_bytes().replace(b"\r\n", b"\n") + b"\0")
    return digest.hexdigest()


def check_commit(commit):
    if not re.fullmatch(r"[0-9a-f]{40}", commit):
        raise ValueError("the commit must be 40 lower-case hex digits")
    return commit


def run_cell(cell, runs, stamp):
    """Rows of one cell, one per method. `stamp` holds the grid, commit and code hash."""
    totals = {method: {} for method in METHODS}
    for block, start in enumerate(range(0, runs, BLOCK_RUNS)):
        counts = score_block(cell, simulate_block(cell, block, min(BLOCK_RUNS, runs - start)))
        for method, values in counts.items():
            for name, value in values.items():
                totals[method][name] = totals[method].get(name, 0) + value
    rows = []
    for method in METHODS:
        row = {
            "schema": SCHEMA, "source": "sim", **stamp, "cell_id": cell.cell_id, "method": method,
            "runs": runs, "claim": "0.95" if RANGES[method][0] else "must_fail",
            "in_range": in_range(method, cell),
        }
        for name, value in totals[method].items():
            if name.endswith("_sum"):
                row["mean_" + name[: -len("_sum")]] = value / runs
            else:
                row[name] = value
                row[name[:-1] + "mc_error_points"] = mc_error_points(value, runs)
        if row["in_range"]:
            row["status"] = status(held_k(row), runs)
        rows.append(row)
    return rows


def _replace(path, data):
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_bytes(data)
    os.replace(temporary, path)


def _finished(path, cells, stamp):
    """Rows of the complete cells in an interrupted shard. A torn last line is dropped."""
    if not path.exists():
        return []
    data = path.read_bytes()
    if not data.endswith(b"\n"):
        _replace(path, data[: data.rfind(b"\n") + 1])
    by_cell = {}
    for row in read_ndjson(path):
        if any(row.get(name) != value for name, value in stamp.items()):
            raise ValueError(f"{path.name} comes from another commit or code; move it away first")
        by_cell.setdefault(row["cell_id"], []).append(row)
    if not set(by_cell) <= {cell.cell_id for cell in cells}:
        raise ValueError(f"{path.name} holds cells of another shard; move it away first")
    return [row for rows in by_cell.values() if len(rows) == len(METHODS) for row in rows]


def shard_cells(grid, shard, shards):
    """Every shard gets a similar share of large and small cells."""
    if not 1 <= shard <= shards:
        raise ValueError("the shard must lie between 1 and the number of shards")
    return sorted(cells_of(grid), key=lambda c: (-c.tasks * c.trials, c.cell_id))[shard - 1 :: shards]


def run_shard(grid, shard, shards, folder, commit, log=print):
    cells = shard_cells(grid, shard, shards)
    stamp = {"grid": grid, "commit": check_commit(commit), "code_sha256": code_sha256()}
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{grid}-{shard}-of-{shards}.ndjson"
    kept = _finished(path, cells, stamp)
    _replace(path, "".join(dumps_line(row) + "\n" for row in kept).encode())
    done = {row["cell_id"] for row in kept}
    began = time.perf_counter()
    for number, cell in enumerate(cells, 1):
        if cell.cell_id in done:
            continue
        lines = "".join(dumps_line(row) + "\n" for row in run_cell(cell, RUNS[grid], stamp))
        with open(path, "ab") as handle:
            handle.write(lines.encode())
        log(f"{number} of {len(cells)} {cell.cell_id} {time.perf_counter() - began:.0f} s")
    return path


def merge(paths, grid, out):
    """One sorted file from all shards; refuses gaps, repeated cells and mixed versions."""
    rows = [row for path in sorted(map(str, paths)) for row in read_ndjson(path)]
    versions = {(row["grid"], row["commit"], row["code_sha256"]) for row in rows}
    if len(versions) != 1 or next(iter(versions))[0] != grid:
        raise ValueError(f"need shards of one version of the grid {grid}, found {len(versions)} version(s)")
    keys = sorted((row["cell_id"], row["method"]) for row in rows)
    expected = sorted((cell.cell_id, method) for cell in cells_of(grid) for method in METHODS)
    if keys != expected:
        raise ValueError(f"shards hold {len(keys)} rows ({len(set(keys))} different), expected {len(expected)}")
    rows.sort(key=lambda row: (row["cell_id"], row["method"]))
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    write_ndjson(out, rows)
    return rows
