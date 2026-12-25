"""Selection, replacement and counting of the mutants. Only committed programs run, in this process."""

import hashlib
import json

import pytest

from b20_traps import family as fam
from b20_traps import mutate
from b20_traps.csvout import csv_bytes
from b20_traps.inproc import run_program


class Runner:
    """Stand-in for the local backend. `results` overrides the answer per program."""

    backend = "local"

    def __init__(self, results):
        self.results, self.contracts, self.codes = results, [], []

    def __call__(self, code, tables, contract, question_id, table_set_id):
        self.codes.append(code)
        self.contracts.append(contract)
        status, result = self.results(code)
        return {"exit_status": status, "result_vars": result, "run_log": {"tables_read": [{}]},
                "exec_id": f"{len(self.codes):016x}", "infra_error": None,
                "code_sha256": hashlib.sha256(code.encode()).hexdigest(), "contract_sha256": "c" * 64}


def job(name, index=0, dev=False, named=True):
    task = {"task_id": "a" * 16, "answer_spec": {"needs_finding": False},
            "tables": [{"path": "data/" + "b" * 16 + "/t.csv"}]}
    label = {"task_id": "a" * 16, "family": name, "mistake_name": "m" if named else None,
             "band_low": 0.0, "band_high": 1.0, "mistake_low": 5.0 if named else None,
             "mistake_high": 6.0 if named else None, "expected_finding": None}
    return {"task": task, "label": label, "tables": {}, "variant": None, "family_index": index,
            "taskset_sha256": "t" * 64, "edits_sha256": "e" * 64, "dev": dev, "fresh_labels": []}


def wrong(code):
    return "ok", {"answer": 100.0 + len(code)}


def kinds(rows):
    return [r["type"] for r in rows]


def test_the_queue_starts_at_k():
    types = ["a", "b", "c"]
    assert mutate.plan_of(0, types, True) == ([2, 3], ["a", "b", "c"])
    assert mutate.plan_of(4, types, False) == ([1, 2, 3], ["b", "c", "a"])


def test_named_mistake_first_then_two_edits_with_their_contracts():
    runner = Runner(wrong)
    rows = mutate.run_question(job("simpson_reversal", index=1), runner)
    assert kinds(rows) == ["named_mistake", "wrong_denominator", "wrong_group_key"]
    assert [r["slot"] for r in rows] == [1, 2, 3] and [r["trial_no"] for r in rows] == [1, 2, 3]
    assert runner.codes[0] == fam.program("simpson_reversal", "naive")
    assert runner.contracts[0] == fam.contract_for("simpson_reversal", naive=True)
    assert runner.contracts[1] == runner.contracts[2] == fam.contract_for("simpson_reversal")


def test_a_discarded_edit_is_replaced_by_the_next_unused_type():
    failing = mutate.mutant_codes("censoring")["drop_filter"]
    rows = mutate.run_question(
        job("censoring"), Runner(lambda c: ("error", None) if c == failing else wrong(c)))
    assert kinds(rows) == ["named_mistake", "drop_filter", "wrong_group_key", "skip_unit_conversion"]
    assert (rows[1]["status"], rows[1]["discard_reason"], rows[1]["trial_no"]) == ("discarded", "not_run", None)
    assert [(r["slot"], r["attempt_no"]) for r in rows[1:]] == [(2, 1), (2, 2), (3, 1)]


def test_the_named_mistake_is_not_replaced_and_slots_can_stay_empty():
    rows = mutate.run_question(job("simpson_reversal"), Runner(lambda c: ("ok", {"answer": 0.5})))
    assert kinds(rows) == ["named_mistake", "drop_filter", "wrong_denominator", "wrong_group_key"]
    assert {r["discard_reason"] for r in rows} == {"graded_correct"}
    report = mutate.summary(rows, [{"task_id": "a" * 16, "family": "simpson_reversal"}])
    assert report["counted"] == 0 and report["empty_slots"] == {"simpson_reversal": 3}
    assert report["questions_without_mutant"] == ["a" * 16]


def test_no_answer_and_same_result():
    rows = mutate.run_question(job("confounding"), Runner(lambda c: ("ok", {"other": 1})))
    assert {r["discard_reason"] for r in rows} == {"no_answer"}
    rows = mutate.run_question(job("confounding"), Runner(lambda c: ("ok", {"answer": 7.0})))
    assert [r["same_result_as"] for r in rows] == [None, "named_mistake", "named_mistake"]
    assert [r["status"] for r in rows] == ["counted"] * 3


def test_without_a_named_mistake_there_are_three_edits():
    rows = mutate.run_question(job("null_effect", named=False), Runner(wrong))
    assert [r["slot"] for r in rows] == [1, 2, 3] and "named_mistake" not in kinds(rows)


def test_dev_never_makes_the_two_held_back_types():
    held = {"wrong_denominator", "repeat_until_significant"}
    for name in mutate.family_names():
        named = name not in ("trap_free", "null_effect")
        rows = mutate.run_question(job(name, dev=True, named=named),
                                   Runner(lambda c: ("error", None)))
        assert not held & set(kinds(rows)), name


def test_an_infrastructure_error_records_nothing():
    from b20_grade.rate import InfraError

    class Broken(Runner):
        def __call__(self, *args):
            return dict(super().__call__(*args), infra_error="no answer")

    with pytest.raises(InfraError):
        mutate.run_question(job("confounding"), Broken(wrong))


def test_positive_control_the_unedited_reference_is_discarded():
    drawn = fam.candidate(fam.load_family("confounding"), "dev", 0)
    tables = {k: csv_bytes(v) for k, v in drawn.tables.items()}
    value = run_program(fam.program("confounding"), tables)["answer"]
    item = job("confounding", named=False)
    item["label"].update(band_low=value - 0.3, band_high=value + 0.3)
    unedited = fam.program("confounding")

    def run(code):
        return "ok", run_program(unedited, tables)

    rows = mutate.run_question(item, Runner(run))
    assert rows and {r["discard_reason"] for r in rows} == {"graded_correct"}


def test_rows_hold_no_code_and_no_values():
    rows = mutate.run_question(job("confounding"), Runner(wrong))
    assert all(tuple(r) == mutate.ROW_FIELDS for r in rows)
    text = json.dumps(rows)
    assert "b20_rt" not in text and "answer" not in text
