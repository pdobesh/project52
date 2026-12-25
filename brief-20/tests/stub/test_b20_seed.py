"""traps/seed.py, loaded by path: traps/ is not a package."""

import hashlib
import importlib.util
from pathlib import Path

PATH = Path(__file__).resolve().parents[2] / "traps" / "seed.py"
SPEC = importlib.util.spec_from_file_location("b20_seed_under_test", PATH)
seed = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(seed)

CHECK = (20270101, "triage", "triage-v1", "group", "0")


def test_seed_rule_of_the_interfaces():
    assert seed.seed_for(*CHECK) == 6206899187888021546
    assert f"{seed.rng_for(*CHECK).standard_normal():.6f}" == "0.623733"


def test_one_generator_per_path():
    first = seed.rng_for(*CHECK).random(100)
    assert (seed.rng_for(*CHECK).random(100) == first).all()
    assert (seed.rng_for(*CHECK[:-1], "1").random(100) != first).any()


def test_opaque_ids():
    assert seed.task_id_for("analysis-v1", 3) == hashlib.sha256(b"analysis-v1/task/3").hexdigest()[:16]
    assert seed.table_set_id_for("analysis-v1", 3) == hashlib.sha256(b"analysis-v1/tables/3").hexdigest()[:16]
