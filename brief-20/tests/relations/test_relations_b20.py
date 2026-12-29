import pytest

from b20_exec import relations as R

ID = "0123456789abcdef"


def col(name, kind="str", unit="", references=""):
    return {"name": name, "type": kind, "unit": unit, "description": "", "references": references}


DICT = {
    "tables": [
        {"name": "parts", "key": "part_id", "columns": [
            col("part_id", "int"), col("machine_id", "int"), col("setting"), col("status"),
            col("energy", "float", "kWh"), col("energy_unit"), col("temp", "int", "degC")]},
    ],
    "cluster": "parts.machine_id",
    "sentinels": [{"column": "parts.temp", "values": [999]}],
    "conversions": [],
}
HEAD = "part_id,machine_id,setting,status,energy,energy_unit,temp\n"
ROWS = ["%d,%d,%s,%s,%d.500000,kWh,%d" % (i, (i - 1) // 4, "A" if (i - 1) // 4 < 3 else "B",
                                         "run" if i % 6 else "setup", i, 999 if i == 3 else 20 + i)
        for i in range(1, 25)]
TABLES = {"parts": HEAD + "\n".join(ROWS) + "\n"}


def contract(**changes):
    base = {
        "tables": ["parts"],
        "population": {"table": "parts", "include": [
            {"column": "parts.status", "op": "eq", "value": "run"}], "dedupe_by": []},
        "unit_of_analysis": ["parts.part_id"], "cluster": "parts.machine_id",
        "outcome": ["parts.temp"], "adjust_for": [],
        "groups": {"column": "parts.setting", "compare": "B", "reference": "A"},
        "measure": {"statistic": "mean", "contrast": "difference"}, "unit": "degC",
        "operation": "compare_levels",
    }
    base.update(changes)
    return base


def apply(relation, c=None, d=DICT, index=0, code=None, tables=TABLES):
    return R.apply_relation(relation, tables=tables, contract=c or contract(), dictionary=d,
                            table_set_id=ID, relation_index=index, code=code)


def rows(out, name="parts"):
    return R.parse_table(out["tables"][name])[1]


def test_every_relation_is_deterministic_and_keeps_inputs():
    for relation in ("dup_rows", "unit_scale", "swap_labels", "permute_outcome",
                     "add_outside_population", "shuffle_rows"):
        first, second = apply(relation), apply(relation)
        assert first["info"]["applicable"], relation
        assert first["tables"] == second["tables"] != TABLES, relation
    assert apply("replay")["tables"] == TABLES


def test_dup_rows_new_keys_same_cluster():
    out = rows(apply("dup_rows"))
    assert len(out) == 48 and len({r[0] for r in out}) == 48
    assert {r[1] for r in out} == {str(i) for i in range(6)}


def test_unit_scale_keeps_sentinel_and_factor():
    out = apply("unit_scale")
    assert out["info"]["factor"] == 4 and out["info"]["answer_factor"] == 4
    values = [r[6] for r in rows(out)]
    assert values[2] == "999" and values[0] == "84"
    assert [r[4] for r in rows(out)][0] == "1.500000"


def test_unit_scale_reexpress_keeps_the_quantity():
    d = dict(DICT, conversions=[{"column": "parts.energy", "unit_column": "parts.energy_unit",
                                 "units": {"kWh": 1, "MJ": 0.25}}])
    out = apply("unit_scale", contract(outcome=["parts.energy"]), d)
    changed = [r for r in rows(out) if r[5] == "MJ"]
    assert out["info"]["mode"] == "reexpress" and len(changed) == 12
    for r in changed:
        assert float(r[4]) * 0.25 == int(r[0]) + 0.5


def test_unit_scale_not_applicable():
    c = contract(measure={"statistic": "proportion", "contrast": "difference"})
    assert not apply("unit_scale", c)["info"]["applicable"]
    time = contract(operation="time_to_event", unit="days",
                    measure={"statistic": "survival", "contrast": "none"})
    assert apply("unit_scale", time)["info"]["applicable"]


def test_swap_labels():
    before, after = rows(apply("none")), rows(apply("swap_labels"))
    assert all({a[2], b[2]} == {"A", "B"} for a, b in zip(before, after))


def test_permute_moves_whole_clusters():
    out = rows(apply("permute_outcome"))
    by_machine = {}
    for r in out:
        by_machine.setdefault(r[1], set()).add(r[2])
    # setup rows are outside the population and keep their label
    inside = {}
    for r in out:
        if r[3] == "run":
            inside.setdefault(r[1], set()).add(r[2])
    assert all(len(v) == 1 for v in inside.values())
    assert sorted(next(iter(v)) for v in inside.values()) == ["A"] * 3 + ["B"] * 3
    assert [r[6] for r in out] == [r[6] for r in rows(apply("none"))]


def test_permute_outcome_values_without_groups():
    c = contract(groups=None, cluster=None, operation="estimate_association")
    before, after = rows(apply("none", c)), rows(apply("permute_outcome", c))
    inside = [i for i, r in enumerate(before) if r[3] == "run"]
    assert sorted(after[i][6] for i in inside) == sorted(before[i][6] for i in inside)
    assert [after[i][6] for i in inside] != [before[i][6] for i in inside]
    assert apply("permute_outcome", c, index=1)["tables"] != apply("permute_outcome", c)["tables"]


def test_add_outside_population():
    out = rows(apply("add_outside_population"))
    added = out[24:]
    assert len(added) == 5 and all(r[3] != "run" for r in added)
    assert {r[6] for r in added} == {str(max(20 + i for i in range(1, 25) if i % 6 and i != 3))}
    assert len({r[0] for r in out}) == len(out)


def test_add_outside_needs_a_rule():
    c = contract(population={"table": "parts", "include": [], "dedupe_by": []})
    out = apply("add_outside_population", c)
    assert not out["info"]["applicable"] and out["tables"] == TABLES


def test_shuffle_keeps_the_rows():
    assert sorted(rows(apply("shuffle_rows"))) == sorted(rows(apply("none")))


def test_rename_columns():
    code = 'df = load_table("parts")\nx = df.temp + df["energy"]\nf = "temp ~ setting"\n'
    out = apply("rename_columns", code=code)
    header = R.parse_table(out["tables"]["parts"])[0]
    assert all(h.startswith("col_") for h in header)
    assert "temp" not in out["code"] and 'load_table("parts")' in out["code"]
    assert out["contract"]["groups"]["column"] == "parts." + header[2]
    compile(out["code"], "x", "exec")


def test_rename_refused_when_a_name_is_a_value():
    tables = {"parts": "status,setting\nsetting,A\n"}
    assert not apply("rename_columns", code="x = 1\n", tables=tables)["info"]["applicable"]


@pytest.mark.parametrize("code", [
    "x = 1\n",
    "import random\nx = 1\n",
    "import random as r\nimport numpy.random\nx = numpy.mean([1])\n",
    "import numpy.random as npr\n",
    "from random import choice, shuffle as mix\n",
    "from numpy import random\n",
    "from numpy.random import default_rng\n",
    "from b20_rt import emit, rng\nemit(answer=1)\n",
    "from b20_rt import *\nemit(answer=1)\n",
    "random = 1\nrng = 2\nx = random + rng\n",
])
def test_an_unused_import_is_not_randomness(code):
    assert not R.uses_random(code)


@pytest.mark.parametrize("code", [
    "import random\nx = random.choice([1, 2])\n",
    "import random as r\nx = r.gauss(0, 1)\n",
    "import random\nf = getattr(random, 'choice')\n",
    "from random import choice\nx = choice([1, 2])\n",
    "from random import shuffle as mix\ndef f(v):\n    mix(v)\n",
    "from random import *\n",
    "import numpy as np\nx = np.random.normal()\n",
    "import numpy.random\nx = numpy.random.rand(3)\n",
    "import numpy.random as npr\nx = npr.rand(3)\n",
    "from numpy import random as rnd\nx = rnd.rand(3)\n",
    "from numpy.random import default_rng\ng = default_rng(1)\n",
    "from numpy.random import *\n",
    "from b20_rt import rng\ng = rng()\n",
    "from b20_rt import *\ng = rng(1)\n",
    "import b20_rt\ng = b20_rt.rng()\n",
    "y = df.sample(frac=0.5)\n",
])
def test_used_randomness_is_detected(code):
    assert R.uses_random(code)


def test_unknown_relation():
    with pytest.raises(R.RelationError):
        apply("other")
