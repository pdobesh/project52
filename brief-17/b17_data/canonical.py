"""Canonical JSON and SHA-256, shared by the Brief 17 packages."""
import hashlib
import json


def _rounded(value):
    if isinstance(value, float):
        return round(value, 6) + 0.0  # -0.0 and 0.0 must give the same hash
    if isinstance(value, dict):
        return {key: _rounded(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_rounded(item) for item in value]
    return value


def dumps(obj) -> str:
    """Sorted keys, no spaces, UTF-8 text, floats rounded to 6 decimals; NaN is rejected."""
    return json.dumps(_rounded(obj), sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False, allow_nan=False)


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()
