"""The two method tables (step 14). Source ``sim``; the unit is one simulated run.

A: run length of a one-sided CUSUM (reference 0.5, limit 5) on iid and AR(1) batches.
B: share of two-sided CUSUM runs that alarm within 30 batches with an estimated baseline.
The simulations estimate these quantities.

``python -m b19_score.tables`` writes results/detail/method-tables-v1.json and prints it.
"""

import json
import math
from pathlib import Path

import numpy as np

from b19_score.stats import cp_interval
from b19_stream.core import seed_for

ROOT = Path(__file__).resolve().parents[1]
ROOT_SEED = 20270101
TABLE_ID = "method-tables-v1"
K, H = 0.5, 5.0
BLOCKS, BLOCK_RUNS = 20, 1000
STEP_CAP = 20000
PHI = 0.5
ROWS_A = ("iid", "ar1")
ROWS_B = {"known": None, "ref-2000": 10, "ref-20000": 100}  # m of delta ~ N(0, 1/m)
GIVEN = {"iid": 931, "ar1": 110, "known": 0.06, "ref-2000": 0.23, "ref-20000": 0.06}


def rng_for(row, block):
    return np.random.Generator(np.random.PCG64(
        seed_for(ROOT_SEED, "stream", TABLE_ID, row, str(block))))


def cusum_step(s, z):
    """One update of the upper sum; an alarm is a sum above H."""
    return np.maximum(0.0, s + z - K)


def run_lengths(row, block, runs=BLOCK_RUNS):
    """First alarm step of every run of one block of table A."""
    rng = rng_for(row, block)
    s, z = np.zeros(runs), np.zeros(runs)
    first = np.zeros(runs, dtype=np.int64)
    for step in range(1, STEP_CAP + 1):
        noise = rng.standard_normal(runs)
        if row == "ar1" and step > 1:
            z = PHI * z + math.sqrt(1 - PHI ** 2) * noise  # total variance 1
        elif row in ROWS_A:
            z = noise
        else:
            raise ValueError(f"unknown row: {row}")
        s = cusum_step(s, z)
        first[(first == 0) & (s > H)] = step
        if first.all():
            return first
    raise RuntimeError(f"{row} block {block}: a run has no alarm after {STEP_CAP} steps")


def alarmed_runs(row, block, runs=BLOCK_RUNS, batches=30):
    """Number of runs of one block of table B with an alarm on either side."""
    rng = rng_for(row, block)
    m = ROWS_B[row]
    delta = 0.0 if m is None else rng.standard_normal(runs) / math.sqrt(m)
    up, down = np.zeros(runs), np.zeros(runs)
    alarmed = np.zeros(runs, dtype=bool)
    for _ in range(batches):
        z = rng.standard_normal(runs) - delta
        up, down = cusum_step(up, z), cusum_step(down, -z)
        alarmed |= (up > H) | (down > H)
    return int(alarmed.sum())


def table_a(row, blocks=BLOCKS):
    lengths = np.concatenate([run_lengths(row, b) for b in range(blocks)])
    n = len(lengths)
    mean = float(lengths.mean())
    half = 1.96 * float(lengths.std(ddof=1)) / math.sqrt(n)
    within = int((lengths <= 60).sum())
    return {"row": row, "runs": n, "total_steps": int(lengths.sum()), "mean_run_length": round(mean, 6),
            "mean_interval": [round(mean - half, 6), round(mean + half, 6)],
            "alarm_within_60": within,
            "alarm_within_60_interval": [round(x, 6) for x in cp_interval(within, n)],
            "given": GIVEN[row]}


def table_b(row, blocks=BLOCKS):
    k = sum(alarmed_runs(row, b) for b in range(blocks))
    n = blocks * BLOCK_RUNS
    return {"row": row, "runs": n, "alarmed": k,
            "interval": [round(x, 6) for x in cp_interval(k, n)],
            "share": round(k / n, 2), "given": GIVEN[row]}


def build():
    return {"schema": "method-tables/v1", "source": "sim", "seed": ROOT_SEED, "k": K, "h": H,
            "a": [table_a(row) for row in ROWS_A], "b": [table_b(row) for row in ROWS_B]}


def to_bytes(tables):
    return (json.dumps(tables, sort_keys=True, indent=1, allow_nan=False) + "\n").encode()


def format_tables(tables):
    out = ["Table A (source sim): one-sided CUSUM run length, estimated",
           "row | mean run length (95%) | alarm within 60 batches | given"]
    for r in tables["a"]:
        low, high = r["mean_interval"]
        c_low, c_high = r["alarm_within_60_interval"]
        out.append(f"{r['row']} | {r['mean_run_length']:.0f} ({low:.0f} to {high:.0f}) | "
                   f"{r['alarm_within_60']} of {r['runs']} [{c_low:.4f}, {c_high:.4f}] | {r['given']}")
    out += ["Table B (source sim): two-sided CUSUM, alarm within 30 batches, estimated",
            "row | alarmed runs (exact 95%) | share | given"]
    for r in tables["b"]:
        low, high = r["interval"]
        out.append(f"{r['row']} | {r['alarmed']} of {r['runs']} [{low:.4f}, {high:.4f}] | "
                   f"{r['share']:.2f} | {r['given']}")
    return "\n".join(out)


def main():
    tables = build()
    target = ROOT / "results" / "detail" / "method-tables-v1.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(to_bytes(tables))
    print(format_tables(tables))


if __name__ == "__main__":
    main()
