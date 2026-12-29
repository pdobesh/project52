"""The detail file of a live run from its side records, on records that the suite itself wrote."""

import json
import sys

import pytest

from agent_fakes import BRIEF
from test_agent_suite import RUN_ID, start, world  # noqa: F401 - world is a fixture

sys.path.append(str(BRIEF / "tools"))

import agent_detail
import make_tables

SUITE = "agent-smoke"


@pytest.fixture
def ran(world):  # noqa: F811
    suite, fake, attempts = start(*world)
    assert suite.run(attempts) == 0
    tmp = world[1]
    side, results = tmp / "side", tmp / "results"
    side.mkdir()
    results.mkdir()
    for name, body in fake.store.items():
        if name.startswith("side/"):
            (side / name.split("/", 1)[1]).write_bytes(body)
    rows = [line for name, body in fake.store.items() if name.startswith("attempts/")
            for line in body.decode().splitlines()]
    # the queue adds run_id to each row; the fake store holds the rows as written
    (results / f"b20-{SUITE}.ndjson").write_text("".join(line + "\n" for line in rows), encoding="utf-8")
    return side, results, len(attempts)


def build(side, results):
    return agent_detail.main(["--side", str(side), "--suite", SUITE, "--results", str(results)])


def first_record(side):
    path = sorted(side.iterdir(), key=lambda p: p.name)[0]
    return path, json.loads(path.read_text(encoding="utf-8"))


def test_the_records_of_a_run_become_the_file_that_make_tables_reads(ran):
    side, results, n = ran
    assert build(side, results) == 0
    out = results / "detail" / "b20-agent-smoke-detail.ndjson"
    found = make_tables.read_ndjson(out)
    assert len(found) == n and {r["run_id"] for r in found} == {RUN_ID}
    assert all({"task_id", "trial_no", "finding_first", "finding_verified"} <= set(r) for r in found)
    assert b"\r" not in out.read_bytes()
    assert build(side, results) == 2  # never overwritten
    assert agent_detail.OUT_NAMES["agent-contrast"] == "b20-agent-detail.ndjson"


def test_a_discarded_record_is_kept_and_is_not_a_duplicate(ran):
    side, results, n = ran
    path, record = first_record(side)
    lost = {k: record[k] for k in agent_detail.ALWAYS} | {"discarded": "ModelCallError"}
    (side / (path.stem + "-0.json")).write_text(json.dumps(lost), encoding="utf-8")
    assert build(side, results) == 0
    assert len(make_tables.read_ndjson(results / "detail" / "b20-agent-smoke-detail.ndjson")) == n + 1


def duplicate(side, results):
    path, record = first_record(side)
    (side / (path.stem + "-9.json")).write_text(json.dumps(record), encoding="utf-8")


def mixed_runs(side, results):
    path, record = first_record(side)
    path.write_text(json.dumps({**record, "run_id": RUN_ID[:-1] + "0"}), encoding="utf-8")


def other_suite(side, results):
    path, _ = first_record(side)
    path.rename(side / path.name.replace("agent-smoke", "agent-contrast"))


def text_in_a_field(side, results):
    path, record = first_record(side)
    record["calls"][0]["errors"] = ["The plan column is the confounder."]
    path.write_text(json.dumps(record), encoding="utf-8")


def unknown_field(side, results):
    path, record = first_record(side)
    path.write_text(json.dumps({**record, "prompt": "x"}), encoding="utf-8")


def unknown_nested_field(side, results):
    path, record = first_record(side)
    record["calls"][0]["text"] = "x"
    path.write_text(json.dumps(record), encoding="utf-8")


def record_missing(side, results):
    first_record(side)[0].unlink()


def rows_of_another_run(side, results):
    path = results / f"b20-{SUITE}.ndjson"
    path.write_text(path.read_text("utf-8").replace(RUN_ID, RUN_ID[:-1] + "0"), encoding="utf-8")


@pytest.mark.parametrize("spoil", [duplicate, mixed_runs, other_suite, text_in_a_field, unknown_field,
                                   unknown_nested_field, record_missing, rows_of_another_run])
def test_refused_and_nothing_written(ran, spoil, capsys):
    side, results, _ = ran
    spoil(side, results)
    assert build(side, results) == 2
    assert not (results / "detail").exists()
    assert "confounder" not in capsys.readouterr().err
