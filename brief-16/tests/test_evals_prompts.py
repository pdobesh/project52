import re

import pytest

from evals import prompting
from evals.dry_run import write_taskset
from evals.grading import load_tasks

TASK = {
    "task_id": "SENTINEL-task", "group_id": "SENTINEL-group", "split": "SENTINEL-split", "variant_no": 987654,
    "ts": "SENTINEL-ts", "service": "api", "summary": "api: made-up {text}",
    **{f"x_{i:02d}": i / 10 for i in range(1, 11)}, **{f"f_{i:02d}": 55.5 + i for i in range(1, 7)},
    "label_observed": "SENTINEL-label", "fault_class": "SENTINEL-label", "confuser_class": "SENTINEL-label",
}


def test_b_minus_the_block_is_a():
    a, b = prompting.template("A"), prompting.template("B")
    assert b.count(prompting.BLOCK_START) == b.count(prompting.BLOCK_END) == 1
    start = b.index(prompting.BLOCK_START)
    end = b.index(prompting.BLOCK_END) + len(prompting.BLOCK_END)
    assert b[:start] + b[end:] == a
    assert prompting.BLOCK_START not in a


def test_the_block_explains_every_signal_and_class_once():
    b = prompting.template("B")
    block = b[b.index(prompting.BLOCK_START):b.index(prompting.BLOCK_END)]
    assert re.findall(r"^- (x_\d\d):", block, re.M) == [f"x_{i:02d}" for i in range(1, 11)]
    assert re.findall(r"^- ([a-z_]+):", block, re.M) == list(prompting.CLASSES)


@pytest.mark.parametrize("arm", prompting.ARMS)
def test_template_lists_all_classes_and_holds_no_solved_example(arm):
    text = prompting.template(arm)
    assert re.findall(r"^- ([a-z_]+)$", text, re.M) == list(prompting.CLASSES)
    assert text.count("{{TASK}}") == 1 and "\r" not in text
    assert text.count("fault_class") == 1  # only the answer format


@pytest.mark.parametrize("arm", prompting.ARMS)
def test_a_prompt_holds_the_planned_fields_in_order_and_no_other(arm):
    text = prompting.render(arm, TASK)
    line = next(row for row in text.splitlines() if row.startswith('{"service"'))
    assert re.findall(r'"([a-z_0-9]+)": ', line) == list(prompting.FIELDS)
    assert '"x_03": 0.300000' in line
    for word in ("SENTINEL", "987654", "f_0", "56.5", "group_id", "split", "variant_no"):
        assert word not in text


def test_same_task_gives_the_same_prompt_whatever_the_key_order():
    assert prompting.render("A", TASK) == prompting.render("A", dict(reversed(list(TASK.items()))))


def test_made_up_tasks_render(tmp_path):
    for task in load_tasks(write_taskset(tmp_path, 2, 2), "test").values():
        assert "{{" not in prompting.render("B", task)


@pytest.mark.parametrize("text", [
    '{"fault_class": "queue_lag"}', ' {"fault_class":"queue_lag"}\n',
])
def test_parser_accepts_the_exact_form(text):
    assert prompting.parse_answer(text) == "queue_lag"


@pytest.mark.parametrize("text", [
    "", "queue_lag", '"queue_lag"', '["queue_lag"]', "null",
    '```json\n{"fault_class": "queue_lag"}\n```',
    'The answer is {"fault_class": "queue_lag"}',
    '{"fault_class": "queue_lag"} {"fault_class": "queue_lag"}',
    '{"fault_class": "queue_lag", "reason": "lag"}',
    '{"fault_class": "crash_loop", "fault_class": "queue_lag"}',
    '{"class": "queue_lag"}', '{"fault_class": ["queue_lag"]}', '{"fault_class": {"a": "queue_lag"}}',
    '{"fault_class": "Queue_Lag"}', '{"fault_class": "queue_lag "}', '{"fault_class": "unknown"}',
    '{"fault_class": null}', "{}", "{'fault_class': 'queue_lag'}", "[" * 100_000,
])
def test_parser_refuses_everything_else(text):
    assert prompting.parse_answer(text) is None
