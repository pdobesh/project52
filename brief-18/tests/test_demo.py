"""The skeleton demo: what it prints with and without a certificate, and on the committed stub."""
import json
from pathlib import Path

import pytest

from b18_certify.run import read_plan
from b18_decide import demo

STUB = Path(__file__).resolve().parents[1] / "fixtures" / "stub"
TASKSET, ARTEFACT = "a" * 64, "b" * 64


def _write(folder, calibration=200, bad=()):
    """Ten golden tasks, `calibration` others, four test tasks. All agree with the rules but the last."""
    tasks, labels, predictions, golden = [], [], [], []
    total = 10 + calibration + 4
    for number in range(total):
        task = f"{number:016x}"
        split = "test" if number >= 10 + calibration else "calibration"
        if number < 10:
            golden.append(task)
        last = number == total - 1
        tasks.append({"task_id": task, "split": split})
        labels.append({"task_id": task, "ambiguous": False,
                       "label_observed": "queue_lag" if number - 10 in bad else "crash_loop"})
        for arm in ("model", "rules"):
            predictions.append({
                "arm": arm, "split": split, "task_id": task, "taskset_sha256": TASKSET, "trial_no": 1,
                "model_id": f"{arm}-1", "artefact_sha256": ARTEFACT if arm == "model" else None,
                "pred": "memory_leak" if last and arm == "rules" else "crash_loop",
                "p_max": 0.9 if arm == "model" else None,
            })
    for name, rows in (("tasks", tasks), ("labels", labels), ("predictions", predictions)):
        text = "".join(json.dumps(row) + "\n" for row in rows)
        (folder / f"{name}.ndjson").write_text(text, encoding="utf-8")
    (folder / "golden-ids.txt").write_text("\n".join(golden) + "\n", encoding="utf-8")
    return folder


def _decisions(text):
    return [line for line in text.splitlines() if line.startswith("decision ")]


def test_29_tasks_without_an_error_certify(tmp_path):
    text = demo.run(_write(tmp_path, 29))
    assert "Certificate: automated 29 of 29, errors 0 of 29, exact one-sided 95% upper bound 0.0981." in text
    assert "certified under the stated assumptions on this data" in text
    reasons = [line.rsplit("reason ", 1)[1] for line in _decisions(text)]
    assert reasons == ["score_passed", "score_below_cutoff", "model_digest_mismatch"]
    assert [" automate " in line for line in _decisions(text)] == [True, False, False]


def test_28_tasks_certify_nothing(tmp_path):
    text = demo.run(_write(tmp_path, 28))
    assert "Certificate: nothing certified, escalate everything. The first cut-off automates 28 tasks" in text
    assert "certified under the stated assumptions" not in text
    lines = _decisions(text)
    reasons = [line.rsplit("reason ", 1)[1] for line in lines]
    assert reasons == ["nothing_certified", "score_passed_uncertified", "model_digest_mismatch"]
    assert all("certified no" in line for line in lines)


def test_an_error_too_many_stops_at_the_first_cutoff(tmp_path):
    folder = _write(tmp_path, 200, bad=range(13))
    text = demo.run(folder)
    assert "errors 13 of 200" in text and "failed, stop" in text
    assert text.count("not tested") == 5
    assert "nothing certified, escalate everything" in text and "cannot certify" not in text
    assert "errors 12 of 200" in demo.run(_write(folder, 200, bad=range(12)))


def test_the_same_input_prints_the_same_bytes_and_both_hashes(tmp_path):
    folder = _write(tmp_path)
    text = demo.run(folder)
    assert text == demo.run(folder)
    assert f"plan_sha256   {read_plan(demo.PLAN_PATH, "sim")}\n" in text
    assert len(text.split("policy_sha256 ")[1].split()[0]) == 64
    assert str(folder) not in text


def test_a_missing_folder_is_an_error_and_not_a_result(tmp_path, capsys):
    assert demo.main([str(tmp_path / "nothing")]) == 2
    captured = capsys.readouterr()
    assert captured.out == "" and captured.err.startswith("error: ")


@pytest.mark.skipif(not (STUB / "predictions.ndjson").is_file(), reason="the stub is not there yet")
def test_the_committed_stub(capsys):
    assert demo.main([str(STUB)]) == 0
    text = capsys.readouterr().out
    # 60 tasks cannot certify: the first cut-off passes far fewer than 29 of them.
    assert "Certificate: nothing certified, escalate everything. The first cut-off automates" in text
    assert len(_decisions(text)) == 3 and "source sim" in text
