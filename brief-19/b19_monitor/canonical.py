"""Canonical JSON bytes: sorted keys, no spaces, floats with 6 decimals, UTF-8, LF.

The same rule as the generator of the streams, so that hashes do not depend on the platform.
The monitor state is *not* written with this module: it keeps full float precision
(see ``monitor.dump_state``).
"""

import hashlib
import json
import math


def _encode(obj) -> str:
    if obj is None:
        return "null"
    if obj is True:
        return "true"
    if obj is False:
        return "false"
    if isinstance(obj, str):
        return json.dumps(obj, ensure_ascii=False)
    if isinstance(obj, int):
        return str(int(obj))
    if isinstance(obj, float):
        if not math.isfinite(obj):
            raise ValueError("NaN and infinity cannot be written")
        text = f"{obj:.6f}"
        return "0.000000" if text == "-0.000000" else text
    if isinstance(obj, dict):
        if not all(isinstance(key, str) for key in obj):
            raise TypeError("object keys must be strings")
        return "{" + ",".join(f"{_encode(k)}:{_encode(obj[k])}" for k in sorted(obj)) + "}"
    if isinstance(obj, (list, tuple)):
        return "[" + ",".join(_encode(item) for item in obj) + "]"
    raise TypeError(f"cannot write {type(obj).__name__}")


def dumps(obj) -> bytes:
    """Canonical bytes of ``obj`` without a line end."""
    return _encode(obj).encode("utf-8")


def dumps_line(obj) -> bytes:
    """Canonical bytes of ``obj`` followed by one LF."""
    return dumps(obj) + b"\n"


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()
