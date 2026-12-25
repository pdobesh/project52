"""Run a COMMITTED script in this process with a stand-in for b20_rt.

For the family checks, the finding rates and the screen of the repository's own programs only. It is
not a sandbox: it never runs a program that a model wrote.
"""

import io
import math
import sys
import types

import numpy as np
import pandas as pd


class ProgramError(RuntimeError):
    pass


def _plain(value):
    if isinstance(value, np.generic):
        value = value.item()
    if isinstance(value, bool) or isinstance(value, str):
        return value
    if isinstance(value, (int, float)) and math.isfinite(value):
        return round(value, 6) + 0 if isinstance(value, float) else value
    raise ProgramError("a result value is not a finite number, bool or string")


def run_program(source, tables, log=None):
    """`tables`: name -> CSV bytes. Returns result_vars; `log` collects (reason, rows dropped)."""
    result = []
    rt = types.ModuleType("b20_rt")

    def load_table(name):
        return pd.read_csv(io.BytesIO(tables[name]), keep_default_na=False, na_values=[""],
                           low_memory=False)

    def emit(*, answer, finding=None, **values):
        if result:
            raise ProgramError("emit was called twice")
        values = dict(answer=answer, finding=finding, **values)
        result.append({k: _plain(v) for k, v in values.items() if v is not None})

    def drop(df, mask, reason):
        mask = np.asarray(mask)
        if mask.dtype != bool or len(mask) != len(df):
            raise ProgramError("drop needs a boolean mask of the same length")
        if log is not None:
            log.append((reason, int(mask.sum())))
        return df[~mask]

    rt.load_table, rt.emit, rt.drop = load_table, emit, drop
    rt.look = lambda data=None, label="": data
    saved = sys.modules.get("b20_rt")
    sys.modules["b20_rt"] = rt
    try:
        exec(compile(source, "<program>", "exec"), {"__name__": "__main__"})
    finally:
        if saved is None:
            del sys.modules["b20_rt"]
        else:
            sys.modules["b20_rt"] = saved
    if not result:
        raise ProgramError("the program did not call emit")
    return result[0]
