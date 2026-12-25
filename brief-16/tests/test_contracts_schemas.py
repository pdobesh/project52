"""The examples of ds-interfaces-v1.md pass their schema; every broken twin fails it."""

import json
import re
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[2]
CONTRACTS = ROOT / "brief-16" / "contracts"
FIXTURES = ROOT / "brief-16" / "fixtures" / "contracts"
NAMES = ("labsim-taskset-v1", "eval-result-v1", "predictions-v1", "inference-log-v1")
TWINS = json.loads((FIXTURES / "broken-twins.json").read_text(encoding="utf-8"))
INTERFACES = (ROOT / "ds-interfaces-v1.md").read_text(encoding="utf-8")


def schema(name):
    return json.loads((CONTRACTS / f"{name}.schema.json").read_text(encoding="utf-8"))


def examples(name):
    text = (FIXTURES / f"{name}.example.ndjson").read_text(encoding="utf-8")
    return [json.loads(line) for line in text.splitlines()]


def json_blocks():
    """Every JSON value of the fenced json blocks: one per line, or one per block."""
    values = []
    for block in re.findall(r"```json\n(.*?)```", INTERFACES, re.S):
        try:
            values.append(json.loads(block))
        except json.JSONDecodeError:
            values += [json.loads(line) for line in block.splitlines()]
    return values


@pytest.mark.parametrize("name", NAMES)
def test_schema_is_valid_and_examples_pass(name):
    Draft202012Validator.check_schema(schema(name))
    assert examples(name)
    for row in examples(name):
        assert not list(Draft202012Validator(schema(name)).iter_errors(row))


@pytest.mark.parametrize("twin", TWINS, ids=lambda t: f"{t['schema']}: {t['why']}")
def test_broken_twin_fails(twin):
    row = dict(examples(twin["schema"])[twin["line"]])
    row.update(twin.get("set", {}))
    if "drop" in twin:
        del row[twin["drop"]]
    assert list(Draft202012Validator(schema(twin["schema"])).iter_errors(row))


def test_taskset_schema_equals_the_interfaces():
    published = [v for v in json_blocks() if v.get("$id") == "labsim-taskset-v1"]
    assert published == [schema("labsim-taskset-v1")]


@pytest.mark.parametrize("name", NAMES[1:])
def test_first_example_is_the_one_of_the_interfaces(name):
    assert examples(name)[0] in json_blocks()


@pytest.mark.parametrize("name", NAMES[1:])
def test_schema_fields_equal_the_table_of_the_interfaces(name):
    section = INTERFACES.split(f"**`{name}`**", 1)[1].split("```json", 1)[0]
    fields = set()
    for cell in re.findall(r"^\|(`[^|]+)\|", section, re.M):
        for part in cell.split(", "):
            names = re.findall(r"`([a-z]+)_?(\d*)`|`([a-z0-9_]+)`", part)
            if " to " in part:
                (stem, first, _), (_, last, _) = names
                fields |= {f"{stem}_{i:02d}" for i in range(int(first), int(last) + 1)}
            else:
                fields |= set(re.findall(r"`([a-z0-9_]+)`", part))
    spec = schema(name)
    spec = spec["$defs"]["request"] if "oneOf" in spec else spec
    assert set(spec["properties"]) == fields == set(spec["required"])
