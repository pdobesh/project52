"""The only writer of CSV, NDJSON and checksums of the task sets."""

import hashlib
import json
import math
import re

import numpy as np
import pandas as pd

SAFE_TEXT = re.compile(r"[A-Za-z0-9_-]*")


def shuffle_with_ids(rng, frame, id_column):
    """Shuffle the rows, then number them from 1 in `id_column`, which becomes the first column."""
    out = frame.iloc[rng.permutation(len(frame))].reset_index(drop=True)
    if id_column in out.columns:
        out = out.drop(columns=id_column)
    out.insert(0, id_column, np.arange(1, len(out) + 1))
    return out


def _cell(value):
    if value is None or value is pd.NA:
        return ""
    if isinstance(value, (bool, np.bool_)):
        return "1" if value else "0"
    if isinstance(value, (int, np.integer)):
        return str(int(value))
    if isinstance(value, (float, np.floating)):
        if math.isnan(value):
            return ""
        if math.isinf(value):
            raise ValueError("an infinite number cannot be written")
        text = f"{value:.6f}"
        return "0.000000" if text == "-0.000000" else text
    text = str(value)
    if not SAFE_TEXT.fullmatch(text):
        raise ValueError(f"text cell outside [A-Za-z0-9_-]: {text!r}")
    return text


def csv_bytes(frame):
    names = [str(c) for c in frame.columns]
    if not all(SAFE_TEXT.fullmatch(n) for n in names):
        raise ValueError("a column name is outside [A-Za-z0-9_-]")
    columns = [[_cell(v) for v in frame[c].array] for c in frame.columns]
    lines = [",".join(names)] + [",".join(row) for row in zip(*columns)]
    return ("\n".join(lines) + "\n").encode("ascii")


def _dump(value):
    if isinstance(value, np.generic):
        value = value.item()
    if value is None or isinstance(value, (bool, int, str)):
        return json.dumps(value)
    if isinstance(value, float):
        if not math.isfinite(value):
            raise ValueError("a number that is not finite cannot be written")
        text = f"{value:.6f}"
        return "0.000000" if text == "-0.000000" else text
    if isinstance(value, (list, tuple)):
        return "[" + ",".join(_dump(v) for v in value) + "]"
    if isinstance(value, dict):
        return "{" + ",".join(f"{json.dumps(k)}:{_dump(value[k])}" for k in sorted(value)) + "}"
    raise TypeError(f"cannot write a value of type {type(value).__name__}")


def ndjson_bytes(rows):
    """The same line form as labsim.core: sorted keys, floats with 6 decimals, LF."""
    return "".join(_dump(row) + "\n" for row in rows).encode("ascii")


def sha256_hex(data):
    return hashlib.sha256(data).hexdigest()
