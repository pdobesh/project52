"""Rule baseline on hand-made tasks. Runs under pytest or as a plain script."""
import hashlib
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from b17_rules import RULES_PATH, predict, rules_sha256  # noqa: E402
from b17_rules.classes import CLASSES  # noqa: E402


def task(**values):
    base = {f"x_{i:02d}": 0.0 for i in range(1, 11)}
    base.update(values)
    return base


def test_classes():
    assert CLASSES == ("cpu_saturation", "memory_leak", "crash_loop",
                       "error_burst", "latency_regression", "queue_lag")


def test_each_feature_gives_its_class():
    for i, name in enumerate(CLASSES, start=1):
        assert predict(task(**{f"x_{i:02d}": 3.0})) == name


def test_abstain():
    assert predict(task()) == "abstain"
    assert predict(task(x_01=2.0)) == "abstain"
    assert predict(task(x_03=-5.0)) == "abstain"


def test_largest_excess_and_tie():
    assert predict(task(x_01=2.5, x_04=4.0)) == "error_burst"
    assert predict(task(x_02=3.0, x_05=3.0)) == "memory_leak"


def test_undefined_features_are_ignored():
    assert predict(task(x_07=9.0, x_08=9.0, x_09=9.0, x_10=9.0)) == "abstain"


def test_rules_file():
    raw = RULES_PATH.read_bytes()
    assert b"\r" not in raw
    assert json.loads(raw)["model_id"] == "triage-rules-v1"
    assert rules_sha256() == hashlib.sha256(raw).hexdigest()


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
    print("rules_sha256", rules_sha256())
