"""tools/append_llm_predictions.py: what it appends and what it refuses."""
import json
import sys
from pathlib import Path

import pytest

sys.path.append(str(Path(__file__).resolve().parents[1] / "tools"))

import append_llm_predictions as tool  # noqa: E402

SET, OTHER, ART, CONFIG = "a" * 64, "b" * 64, "c" * 64, "d" * 64
TASKS = ("0000000000000aaa", "0000000000000bbb")
MODEL = tool.planfile.load_plan()["nova_lite"]["model_id"]


def row(task, arm, trial=1, **change):
    base = {"taskset_sha256": SET, "task_id": task, "split": "test", "arm": arm, "model_id": "triage-clf",
            "artefact_sha256": ART if arm == "model" else None, "config_hash": None, "trial_no": trial,
            "pred": "queue_lag", "p": None, "p_max": None, "run_id": "b17-release"}
    if arm == "llm":
        base.update(model_id=MODEL, config_hash=CONFIG, run_id="b17-scoreboard", pred="abstain")
    return dict(base, **change)


def handover_rows():
    return [row(task, arm) for task in TASKS for arm in ("majority", "rules", "model")]


def llm_rows():
    return [row(task, "llm", trial) for task in TASKS for trial in (1, 2, 3)]


def ndjson(rows):
    return "".join(json.dumps(r) + "\n" for r in rows).encode()


def world(root, base, new):
    for name, data in (("config/tasksets.lock.json", json.dumps({"triage-llm-v1": {"taskset_sha256": SET}})),
                       ("evals/prompt-lock.json", json.dumps({"config_hash": CONFIG}))):
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(data, encoding="utf-8")
    for name, data in ((tool.HANDOVER, base), (tool.LLM, new)):
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_bytes(data)
    return root / tool.HANDOVER


def test_appends_and_keeps_the_bytes(tmp_path):
    base, new = ndjson(handover_rows()), ndjson(llm_rows())
    target = world(tmp_path, base, new)
    assert tool.main([], root=tmp_path) == 0
    assert target.read_bytes() == base + new
    assert [p.name for p in target.parent.iterdir()] == [target.name]
    assert tool.main([], root=tmp_path) == 1  # a second run adds nothing
    assert target.read_bytes() == base + new


def changed(**change):
    rows = llm_rows()
    rows[0].update(change)
    return ndjson(rows)


BAD_LLM = {
    "response text": changed(response="the model said"),
    "prompt text": changed(prompt="classify this"),
    "text as pred": changed(pred="I think it is queue_lag"),
    "missing field": ndjson([{k: v for k, v in r.items() if k != "run_id"} for r in llm_rows()]),
    "unknown task": changed(task_id="ffffffffffffffff"),
    "other arm": changed(arm="rules"),
    "other set": changed(taskset_sha256=OTHER),
    "other split": changed(split="calibration"),
    "other model": changed(model_id="triage-clf"),
    "other config": changed(config_hash=OTHER),
    "an artefact": changed(artefact_sha256=ART),
    "probabilities": changed(p=[1, 0, 0, 0, 0, 0]),
    "two runs": changed(run_id="b17-other"),
    "trial above the plan": changed(trial_no=4),
    "trial as bool": changed(trial_no=True),
    "row twice": ndjson(llm_rows() + llm_rows()[:1]),
    "row missing": ndjson(llm_rows()[1:]),
    "field twice": ndjson(llm_rows()).replace(b'{"', b'{"split": "test", "', 1),
    "NaN": ndjson(llm_rows()).replace(b'"p_max": null', b'"p_max": NaN', 1),
    "CRLF": ndjson(llm_rows()).replace(b"\n", b"\r\n"),
    "no final LF": ndjson(llm_rows())[:-1],
    "account number": changed(run_id="1234" * 3),
    "empty": b"",
    "not JSON": b"nonsense\n",
}


@pytest.mark.parametrize("name", sorted(BAD_LLM))
def test_refuses_llm_rows(tmp_path, capsys, name):
    base = ndjson(handover_rows())
    target = world(tmp_path, base, BAD_LLM[name])
    assert tool.main([], root=tmp_path) == 1
    assert target.read_bytes() == base
    said = capsys.readouterr().err
    assert "append_llm_predictions:" in said and "the model said" not in said


def two_artefacts():
    rows = handover_rows()
    rows[2]["artefact_sha256"] = OTHER
    return rows


def two_runs():
    rows = handover_rows()
    rows[0]["run_id"] = "b17-other"
    return rows


@pytest.mark.parametrize("rows", [two_artefacts(), two_runs(), handover_rows() * 2,
                                  [r for r in handover_rows() if r["arm"] != "model"]])
def test_refuses_a_bad_handover_file(tmp_path, rows):
    base = ndjson(rows)
    target = world(tmp_path, base, ndjson(llm_rows()))
    assert tool.main([], root=tmp_path) == 1
    assert target.read_bytes() == base


def test_needs_the_prompt_lock(tmp_path):
    world(tmp_path, ndjson(handover_rows()), ndjson(llm_rows()))
    (tmp_path / "evals" / "prompt-lock.json").unlink()
    assert tool.main([], root=tmp_path) == 1


def test_a_failed_replace_keeps_the_file(tmp_path, monkeypatch):
    base = ndjson(handover_rows())
    target = world(tmp_path, base, ndjson(llm_rows()))

    def fail(*_):
        raise OSError("disk")

    monkeypatch.setattr(tool.os, "replace", fail)
    assert tool.main([], root=tmp_path) == 1
    assert target.read_bytes() == base
    assert [p.name for p in target.parent.iterdir()] == [target.name]
