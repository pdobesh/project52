import copy
import subprocess
import sys

import pytest

from evalqueue import nova_lite_cost
from evals import dry_run, prompting
from evalstats import decide, e_value
from plan import planfile

ROOT = planfile.ROOT


@pytest.fixture(scope="module")
def plan():
    return planfile.load_plan()


def test_hash_ignores_layout_and_key_order_but_no_value(plan):
    digest = planfile.plan_sha256(plan)
    assert planfile.plan_sha256(dict(reversed(list(plan.items())))) == digest
    changed = copy.deepcopy(plan)
    changed["stopping_rule"]["e_threshold"] = 19
    assert planfile.plan_sha256(changed) != digest
    assert b"\r" not in planfile.canonical(plan)


def test_a_deviation_row_does_not_change_the_hash(tmp_path):
    folder = tmp_path / "plan"
    folder.mkdir()
    for name in ("planfile.py", "analysis-plan-v1.yaml", "deviations.md"):
        (folder / name).write_bytes((ROOT / "plan" / name).read_bytes())

    def digest():
        done = subprocess.run([sys.executable, "-m", "plan.planfile", "sha256"], cwd=tmp_path,
                              capture_output=True, text=True, check=True)
        return done.stdout.strip()

    before = digest()
    assert before == planfile.plan_sha256(planfile.load_plan())
    with open(folder / "deviations.md", "a", encoding="utf-8", newline="\n") as handle:
        handle.write("| 2027-01-20 | v1 | example | example | none | none |\n")
    assert digest() == before
    path = folder / "analysis-plan-v1.yaml"
    path.write_bytes(path.read_bytes().replace(b"max_tasks: 200", b"max_tasks: 210"))
    assert digest() != before


def test_unfilled_fields_are_found():
    found = planfile.unfilled({"a": "TO_FILL later", "b": {"c": None, "d": ["x", " "]}, "e": 0, "f": False})
    assert found == ["a", "b.c", "b.d[1]"]


def test_a_complete_plan_has_no_problems_and_a_changed_file_has(tmp_path):
    folder = dry_run.write_taskset(tmp_path)
    plan = dry_run.filled_plan(folder)
    assert planfile.problems(plan, folder) == []
    plan["arms"]["B"]["prompt_sha256"] = "0" * 64
    assert planfile.problems(plan, folder) == ["prompt B is not the one in the plan"]
    tasks = folder / "tasks.ndjson"
    tasks.write_bytes(tasks.read_bytes() + b"\n")
    assert "tasks.ndjson does not match SHA256SUMS" in planfile.problems(plan, folder)


def test_plan_names_the_prompts_and_fields_in_use(plan):
    for arm in prompting.ARMS:
        assert plan["arms"][arm]["prompt_sha256"] == prompting.prompt_sha256(arm)
        assert (ROOT / plan["arms"][arm]["prompt"]).read_bytes().decode() == prompting.template(arm)
    assert tuple(plan["prompt_rules"]["task_fields"]) == prompting.FIELDS


def test_order_is_a_fixed_permutation(plan):
    ids = [f"{i:016x}" for i in range(50)]
    order = planfile.planned_order(plan, ids)
    assert sorted(order) == ids and order != ids
    assert planfile.planned_order(plan, reversed(ids)) == order


def test_the_rule_in_the_code_is_the_rule_of_the_plan(plan):
    rule = plan["stopping_rule"]
    for n in range(rule["look_every_tasks"], rule["max_tasks"] + 1, rule["look_every_tasks"]):
        for b in range(0, n + 1, 3):
            for c in range(0, n - b + 1, 3):
                ratio = (rule["ratio_b"] / 0.5) ** b * (rule["ratio_c"] / 0.5) ** c
                if e_value(b, c) >= rule["e_threshold"]:
                    expected = "B"
                elif ratio <= rule["futility_threshold"]:
                    expected = "no_difference"
                else:
                    expected = "no_decision" if n == rule["max_tasks"] else "continue"
                assert decide(b, c, n) == expected, (b, c, n)
    assert decide(10, 0, rule["look_every_tasks"] + 1) == "continue"


def test_calls_stay_inside_the_cap(plan):
    cap = plan["call_cap"]
    assert cap["probe"] + cap["pilot"] + cap["ab"] + cap["aa"] <= cap["brief_total"] == 2000
    assert 60 * 3 * 2 == cap["pilot"]


def test_prices_are_those_of_the_queue(plan):
    prices = plan["guard_metrics"]
    assert nova_lite_cost(1_000_000, 0) == f"{float(prices['price_usd_per_million_input_tokens']):.6f}"
    assert nova_lite_cost(0, 1_000_000) == f"{float(prices['price_usd_per_million_output_tokens']):.6f}"
