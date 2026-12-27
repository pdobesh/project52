"""Fixed-threshold triage rules (triage-rules-v1).

The thresholds come from the meaning of the fields (a robust z-score above 2 is
unusual), not from labels or the generator. x_07 to x_10 have no defined meaning
and are not used.
"""
import hashlib
import json
from pathlib import Path

from .classes import CLASSES

RULES_PATH = Path(__file__).with_name("rules-v1.json")
_THRESHOLDS = json.loads(RULES_PATH.read_text(encoding="utf-8"))["thresholds"]


def predict(task: dict) -> str:
    """Class with the largest excess over its threshold, else "abstain".

    A tie goes to the class that comes first in CLASSES.
    """
    best, best_excess = "abstain", 0.0
    for name in CLASSES:
        rule = _THRESHOLDS[name]
        excess = task[rule["feature"]] - rule["above"]
        if excess > best_excess:
            best, best_excess = name, excess
    return best


def rules_sha256() -> str:
    """SHA-256 of the bytes of rules-v1.json."""
    return hashlib.sha256(RULES_PATH.read_bytes()).hexdigest()
