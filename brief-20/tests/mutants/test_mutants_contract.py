import copy
import json

import pytest

from b20_exec import contract as ct
from b20_traps import family as fam

TRAP_FREE_VARIANTS = ("share", "weight")


def family_contracts():
    return [pytest.param(p, id=f"{p.parent.name}-{p.name}")
            for p in sorted(fam.TRAPS.glob("*/contract*.json"))]


def base():
    return {
        "tables": ["visits"],
        "population": {"table": "visits", "include": [{"column": "visits.site", "op": "eq", "value": "north"}],
                       "dedupe_by": []},
        "unit_of_analysis": ["visits.person_id"], "cluster": "visits.person_id", "outcome": ["visits.score"],
        "groups": {"column": "visits.plan", "compare": "b", "reference": "a"}, "adjust_for": [],
        "missing": "none_expected", "censoring": None, "sentinels": [],
        "measure": {"statistic": "mean", "contrast": "difference"}, "operation": "compare_levels",
        "unit": "points", "test": {"name": "welch_t", "alpha": 0.05, "sides": 2}, "n_tests": 1,
        "correction": "none", "looks": 1, "stopping_rule": {"kind": "fixed_n", "planned_n": None}, "seeds": [],
    }


DICTIONARY = {"tables": [{"name": "visits", "columns": [{"name": n} for n in
                                                       ("person_id", "site", "plan", "score")]}]}


def changed(**fields):
    value = base()
    for key, item in fields.items():
        value[key] = item
    return value


def codes(value, **kwargs):
    return {e["code"] for e in ct.validate(value, **kwargs)}


def test_the_schema_has_19_required_fields():
    schema = ct.load_schema()
    assert len(schema["required"]) == 19 and set(schema["required"]) == set(schema["properties"])


@pytest.mark.parametrize("path", family_contracts())
def test_every_family_contract_passes(path):
    value = json.loads(path.read_text(encoding="utf-8"))
    name = path.parent.name
    variant = path.name.split(".")[1] if path.name.count(".") == 2 else None
    module = fam.load_family(name)
    for index in range(40):
        drawn = fam.candidate(module, "dev", index)
        drawn_variant = drawn.params.get("variant")
        if fam.contract_for(name, drawn.params, naive="naive" in path.name) == value:
            assert variant is None or drawn_variant == variant
            break
    else:
        raise AssertionError("no question uses this contract")
    assert ct.validate(value, dictionary=drawn.dictionary) == []
    jsonschema = pytest.importorskip("jsonschema")
    jsonschema.Draft202012Validator(ct.load_schema()).validate(value)


def test_twelve_families_carry_a_naive_contract():
    named = {p.parent.name for p in fam.TRAPS.glob("*/contract_naive.json")}
    assert len(named) == 12 and not named & {"trap_free", "null_effect"}


@pytest.mark.parametrize("code, value", [
    ("missing_field", {k: v for k, v in base().items() if k != "looks"}),
    ("unknown_field", changed(note="x")),
    ("wrong_type", changed(n_tests="1")),
    ("wrong_type", changed(looks=True)),
    ("not_allowed", changed(operation="guess")),
    ("not_allowed", changed(tables=["visits", "visits"])),
    ("out_of_range", changed(looks=0)),
    ("X1", changed(cluster="other.person_id")),
    ("X2", changed(test=None)),
    ("X2", changed(n_tests=0)),
    ("X3", changed(groups=None, operation="estimate_level")),
    ("X4", changed(operation="time_to_event")),
    ("X5", changed(groups={"column": "visits.plan", "compare": "a", "reference": "a"})),
    ("X6", changed(outcome=["visits.score", "visits.plan"])),
    ("X6", changed(operation="test_many", test=None, n_tests=0)),
])
def test_one_case_for_every_error_code(code, value):
    errors = ct.validate(value)
    assert code in {e["code"] for e in errors}
    assert len(errors) <= 5 and all(set(e) == {"path", "code", "allowed"} for e in errors)


def test_x7_x8():
    assert codes(base(), seeds=[1]) == {"X7"}
    assert codes(changed(tables=["visits", "extra"]), dictionary=DICTIONARY) == {"unknown_table"}
    assert codes(changed(outcome=["visits.height"]), dictionary=DICTIONARY) == {"unknown_column"}
    assert ct.validate(base(), dictionary=DICTIONARY, seeds=[]) == []


@pytest.mark.parametrize("value", [
    changed(cluster=None),
    changed(looks=20, stopping_rule={"kind": "until_significant", "planned_n": None}),
    changed(sentinels=[{"column": "visits.score", "values": [999], "action": "keep"}]),
    changed(groups=None, operation="estimate_level", measure={"statistic": "mean", "contrast": "none"}),
])
def test_wrong_but_understandable_passes(value):
    assert ct.validate(value) == []


def test_errors_do_not_repeat_what_the_caller_sent():
    value = changed(secretword="hidden-value", operation="zzz_operation", unit="u" * 40,
                    outcome=["visits.Bad Column"])
    text = json.dumps(ct.validate(value))
    for sent in ("secretword", "hidden-value", "zzz_operation", "uuuu", "Bad Column"):
        assert sent not in text


PINNED = "ee0afd755baf30b6359569e9a9db0485ba643dfe972506d2612533e32c96f73f"


def test_canonical_form():
    one = base()
    shuffled = json.loads(json.dumps(one, sort_keys=True, indent=3))
    shuffled["n_tests"], shuffled["looks"] = 1.0, 1.0
    assert ct.contract_sha256(one) == ct.contract_sha256(shuffled) == PINNED
    assert ct.canonical_bytes(one).endswith(b"}\n") and b" " not in ct.canonical_bytes(one)
    for key, value in [("unit", "h"), ("seeds", [1]), ("cluster", None), ("looks", 2)]:
        assert ct.contract_sha256(changed(**{key: value})) != PINNED


def test_order_without_meaning_is_sorted_and_seed_order_is_kept():
    a = changed(tables=["b", "a", "b"], adjust_for=["visits.z", "visits.a"])
    b = changed(tables=["a", "b"], adjust_for=["visits.a", "visits.z"])
    assert ct.canonical_bytes(a) == ct.canonical_bytes(b)
    assert ct.canonical_bytes(changed(seeds=[1, 2])) != ct.canonical_bytes(changed(seeds=[2, 1]))
    in_list = [{"column": "visits.site", "op": "in", "value": v} for v in (["b", "a"], ["a", "b"])]
    hashes = {ct.contract_sha256(changed(population={"table": "visits", "include": [c], "dedupe_by": []}))
              for c in in_list}
    assert len(hashes) == 1


@pytest.mark.parametrize("text", ['{"a":1,"a":2}', '{"a":NaN}', '{"a":Infinity}', "[1]", "{"])
def test_parse_refuses(text):
    with pytest.raises(ct.ContractError):
        ct.parse(text)


def test_canonical_bytes_refuses_unknown_fields_and_non_finite_numbers():
    nested = copy.deepcopy(base())
    nested["population"]["extra"] = 1
    for value in (changed(extra=1), nested, changed(looks=float("nan"))):
        with pytest.raises(ct.ContractError):
            ct.canonical_bytes(value)
    with pytest.raises(ct.ContractError):
        ct.check(changed(looks=0))
    assert ct.check(base()) == ct.canonical_bytes(base())
