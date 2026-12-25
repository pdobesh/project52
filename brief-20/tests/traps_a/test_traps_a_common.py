"""Common code of the trap families: seed rule, writer, IDs, stand-in runtime and `source()`."""

import numpy as np
import pandas as pd
import pytest

from b20_traps import family as fam
from b20_traps.build import source
from b20_traps.csvout import csv_bytes, ndjson_bytes, shuffle_with_ids
from b20_traps.inproc import ProgramError, run_program


def test_seed_rule():
    assert fam.seed.seed_for(20270101, "triage", "triage-v1", "group", "0") == 6206899187888021546
    rng = fam.seed.rng_for(20270101, "triage", "triage-v1", "group", "0")
    assert f"{rng.standard_normal():.6f}" == "0.623733"


def test_no_seed_or_id_is_shared_between_purposes():
    seeds, ids = [], []
    for purpose, taskset in fam.TASKSET_IDS.items():
        for name in fam.FAMILIES:
            seeds += [fam.seed.seed_for(fam.ROOT_SEED, "analysis", taskset,
                                        f"{purpose}-{name}-{part}", "0")
                      for part in ("params", "rows")]
        ids += [fam.seed.task_id_for(taskset, i) for i in range(100)]
        ids += [fam.seed.table_set_id_for(taskset, i) for i in range(100)]
    assert len(set(seeds)) == len(seeds)
    assert len(set(ids)) == len(ids)


def test_csv_form():
    frame = pd.DataFrame({"a": [1, 2], "b": [-0.0, np.nan], "c": [True, False], "d": ["x", "y_1"]})
    assert csv_bytes(frame) == b"a,b,c,d\n1,0.000000,1,x\n2,,0,y_1\n"
    with pytest.raises(ValueError):
        csv_bytes(pd.DataFrame({"a": ["has,comma"]}))
    with pytest.raises(ValueError):
        csv_bytes(pd.DataFrame({"a": [np.inf]}))


def test_ndjson_form():
    assert ndjson_bytes([{"b": 1.5, "a": None}]) == b'{"a":null,"b":1.500000}\n'


def test_shuffled_ids_start_at_one():
    frame = shuffle_with_ids(np.random.Generator(np.random.PCG64(1)),
                             pd.DataFrame({"v": range(10)}), "row_id")
    assert list(frame.columns) == ["row_id", "v"]
    assert list(frame["row_id"]) == list(range(1, 11))
    assert list(frame["v"]) != list(range(10))


@pytest.mark.parametrize("code", [
    "import b20_rt",
    "import b20_rt\nb20_rt.emit(answer=float('nan'))",
    "import b20_rt\nb20_rt.emit(answer=1)\nb20_rt.emit(answer=2)",
])
def test_stand_in_runtime_refuses(code):
    with pytest.raises(ProgramError):
        run_program(code, {})


def test_source_gives_the_screen_what_it_reads():
    src = source()
    candidate = src.candidate("confounding", "dev", 0)
    assert candidate.expected_finding is None
    assert candidate.tables["accounts"].startswith("account_id,coached,")
    assert candidate.contract["adjust_for"] == ["accounts.prior_index"]
    fresh = src.fresh_tables(candidate, 0)
    assert fresh != candidate.tables and fresh == src.fresh_tables(candidate, 0)
    assert fresh != src.fresh_tables(candidate, 1)


def test_variant_contract_overrides_the_family_file():
    assert fam.contract_for("confounding", {"variant": "absent"}) == fam.contract_for("confounding")
    assert fam.contract_for("trap_free", naive=True) is None
