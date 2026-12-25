"""Shared helpers of the tests of families 7 to 14."""

import io
from functools import lru_cache

import pandas as pd

from b20_traps import family as fam
from b20_traps.csvout import csv_bytes
from b20_traps.inproc import run_program

MINE = ("survivorship", "duplicate_leakage", "unit_mixup", "sentinel_outliers", "censoring",
        "pseudo_replication", "trap_free", "null_effect")


@lru_cache(maxsize=None)
def draw(name, index=0, effect=None):
    module = fam.load_family(name)
    c = fam.candidate(module, "dev", index, effect=effect)
    return c, {k: csv_bytes(v) for k, v in c.tables.items()}


def frames(tables):
    return {k: pd.read_csv(io.BytesIO(v)) for k, v in tables.items()}


def run(name, which, tables):
    return run_program(fam.program(name, which), tables)


def of_variant(variant, limit=60):
    for index in range(limit):
        c, tables = draw("trap_free", index)
        if c.params["variant"] == variant:
            return c, tables
    raise AssertionError(f"no candidate of variant {variant}")
