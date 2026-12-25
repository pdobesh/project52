"""The frozen set evalruns-v1: same bytes on a rebuild, row contract, nothing in the rows tells the truth."""

import json
import re
import shutil

import jsonschema
import pytest
import yaml

from labsim import build_evalruns as be
from labsim import core

SCHEMA = core.SCHEMA_PATH.with_name("eval-result-v1.schema.json")


@pytest.fixture(scope="module")
def rows():
    return {key: core.read_ndjson(be.FROZEN / "data" / f"{key}.ndjson") for key in be.SCENARIOS}


def test_rebuild_gives_the_same_bytes():
    assert be.differences() == []


def test_a_changed_byte_is_found(tmp_path):
    copy = tmp_path / "copy"
    shutil.copytree(be.FROZEN, copy)
    path = copy / "data" / "s01.ndjson"
    path.write_bytes(path.read_bytes().replace(b'"wrong"', b'"wrOng"', 1))
    (copy / "extra.txt").write_text("x")
    assert be.differences(copy) == ["data/s01.ndjson", "extra.txt"]


def test_taskset_is_valid():
    assert core.validate_taskset(be.FROZEN) == []


def test_a_frozen_set_is_not_overwritten(tmp_path):
    (tmp_path / "old").write_text("x")
    with pytest.raises(FileExistsError):
        be.build(tmp_path, generator_commit="0" * 40, frozen_at=be.OCCURRED_AT)


def test_rows_follow_eval_result_v1(rows):
    schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
    validator = jsonschema.Draft202012Validator(schema)
    assert not validator.is_valid({**rows["s01"][0], "source": "simulated"})
    for scenario_rows in rows.values():
        assert len(scenario_rows) == be.TASKS * len(be.ARMS) * be.TRIALS
        for row in scenario_rows:
            assert validator.is_valid(row)
            assert (row["source"], row["synthetic"], row["violation"]) == ("sim", True, False)
            assert row["outcome"] == ("correct" if row["is_correct"] else "wrong")
            assert re.fullmatch(r"b16-\d{8}T\d{6}Z-[0-9a-f]{8}", row["run_id"])
        assert len({row["run_id"] for row in scenario_rows}) == 1


def test_every_task_has_every_arm_and_trial_once(rows):
    tasks = core.read_ndjson(be.FROZEN / "tasks.ndjson")
    for key, scenario_rows in rows.items():
        expected = [
            (task["task_id"], arm, trial)
            for task in tasks
            if task["split"] == key
            for arm in be.ARMS
            for trial in range(1, be.TRIALS + 1)
        ]
        assert [(r["task_id"], r["arm"], r["trial_no"]) for r in scenario_rows] == expected
    assert len({task["task_id"] for task in tasks}) == be.TASKS * len(be.SCENARIOS)


def test_names_and_rows_do_not_tell_the_scenario():
    names = [p.relative_to(be.FROZEN).as_posix() for p in be.FROZEN.rglob("*") if p.is_file()]
    assert all(re.fullmatch(r"data/s\d\d\.ndjson", n) for n in names if n.startswith("data/"))
    truth = [word for s in be.SCENARIOS.values() for word in (s["purpose"], s["model"])]
    truth += ["pass_rate", "rho_", "sigma_", "always_"]
    for name in names:
        text = (be.FROZEN / name).read_text(encoding="utf-8")
        found = [word for word in truth if word in text]
        assert bool(found) == (name == "dgp.yaml"), name  # dgp.yaml is the positive control


def test_dgp_holds_every_parameter_and_no_fitted_scenario():
    dgp = yaml.safe_load((be.FROZEN / "dgp.yaml").read_text(encoding="utf-8"))
    assert dgp == json.loads(json.dumps(be.dgp()))
    rates = [s["pass_rates"] for s in dgp["scenarios"].values()]
    assert [0.6, 0.6] in rates and [0.6, 0.75] in rates and [0.6, 0.7] in rates
    assert {s["model"] for s in dgp["scenarios"].values()} == set(be.SIMULATORS)


def test_the_set_stays_small():
    assert sum(p.stat().st_size for p in be.FROZEN.rglob("*") if p.is_file()) < 5_000_000
