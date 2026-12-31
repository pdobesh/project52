"""Offline scoreboard, cascade, leakage and cost on the stubs, with made-up llm answers, into the README."""
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tools"), str(ROOT / "plan")]

import build_readme  # noqa: E402
import cost  # noqa: E402
import leakage  # noqa: E402
import planfile  # noqa: E402
import score_offline  # noqa: E402
from b17_release import inputs  # noqa: E402

SCHEMA_FIELDS = {"run_id", "suite_id", "task_id", "arm", "source", "taskset_sha256", "plan_sha256",
                 "config_hash", "trial_no", "outcome", "is_correct", "violation", "synthetic",
                 "input_tokens", "output_tokens", "cost_usd", "latency_ms", "occurred_at"}


def stub_world(tmp_path):
    """The two stubs under the names of the frozen sets, and the real plan pinned to them."""
    lock = json.loads((ROOT / "config" / "tasksets.lock.json").read_text(encoding="utf-8"))
    mine = {"triage-v1": "triage-stub", "triage-llm-v1": "triage-llm-stub"}
    mine = {name: {"path": str(ROOT / lock[stub]["path"]), "taskset_sha256": lock[stub]["taskset_sha256"]}
            for name, stub in mine.items()}
    (tmp_path / "config").mkdir()
    (tmp_path / "config" / "tasksets.lock.json").write_text(json.dumps(mine), encoding="utf-8")
    plan = planfile.load_plan()
    for name, entry in mine.items():
        plan["tasksets"][name]["taskset_sha256"] = entry["taskset_sha256"]
    return plan


def test_drill_numbers_need_rows_of_the_plan(tmp_path):
    plan = planfile.load_plan()
    build_readme.check_drill_plan(tmp_path, plan)
    (tmp_path / "b17-drill.ndjson").write_text('{"plan_sha256": "other"}\n', encoding="utf-8")
    with pytest.raises(ValueError):
        build_readme.check_drill_plan(tmp_path, plan)


def test_scoreboard_and_leakage_reach_the_readme(tmp_path):
    plan = stub_world(tmp_path)
    main, llm_set = (inputs.TaskFiles(tmp_path, name) for name in score_offline.SETS)
    oof = [{"task_id": t["task_id"], "p_max": 0.5 + i / 100} for i, t in enumerate(main.split("train"))]
    unsure = {t["task_id"] for t in llm_set.split("test")[:3]} | {main.split("test")[0]["task_id"]}

    def predict(task):
        top = 0.1 if task["task_id"] in unsure else 0.99
        return [top] + [(1 - top) / 5 * 0.1] * 5

    llm = [{"arm": "llm", "task_id": t["task_id"], "trial_no": trial, "taskset_sha256": llm_set.sha256,
            "plan_sha256": planfile.plan_sha256(plan), "is_correct": trial < 3, "cost_usd": "0.000036",
            "latency_ms": 100.0, "source": "measured", "outcome": "correct"}
           for t in llm_set.split("test") for trial in (1, 2, 3)]
    rows, cascade = score_offline.score(tmp_path, plan, predict, oof, llm, "r", "2027-01-01T00:00:00Z")
    assert all(set(row) == SCHEMA_FIELDS for row in rows)
    assert len(rows) == 4 * (len(main.split("test")) + len(llm_set.split("test")))
    assert {(row["suite_id"], row["taskset_sha256"]) for row in rows} == {
        ("b17-scoreboard-offline-triage-v1", main.sha256),
        ("b17-scoreboard-offline-triage-llm-v1", llm_set.sha256)}
    assert len(cascade["escalated"][llm_set.sha256]) == 3
    sent = [r for r in rows if r["arm"] == "cascade" and r["task_id"] in unsure]
    assert sorted(r["outcome"] == "escalated" for r in sent) == [False, False, False, True]
    assert {r["cost_usd"] for r in sent} == {"0.000108", "0"}
    assert 0 <= cascade["random_deferral"][llm_set.sha256]["mean_correct"] <= 8

    results = tmp_path / "results"
    score_offline.write(results, rows, cascade)
    scored, partial = (score_offline.read_ndjson(results / name) for name in (
        "b17-scoreboard-offline.ndjson", "detail/b17-scoreboard-offline-partial.ndjson"))
    assert len(scored) + len(partial) == len(rows)
    assert not any(row["outcome"] == "escalated" for row in scored)
    # The whole arm moves, not only its escalated tasks: what is left would look like a score.
    assert {(row["arm"], row["taskset_sha256"]) for row in partial} == {("cascade", main.sha256)}
    assert len(partial) == len(main.split("test"))
    (results / "b17-scoreboard.ndjson").write_text(
        "".join(json.dumps(row) + "\n" for row in llm), encoding="utf-8")
    table = leakage.leakage(tmp_path, plan)
    assert [row["n"] for row in table["rows"]] == [36, 36, 12]
    leakage.write(results, table)
    text = (ROOT / "README.md").read_text(encoding="utf-8")
    built = build_readme.build(text, results, plan)
    for wanted in ("|majority|", "|rules|", "|model|", "|llm|8 of 8|", "|cascade|", "|group folds|",
                   "Random deferral", "3 of 8", "Sensitivity table", "|llm|8|5.33 of 8|"):
        assert wanted in built


def test_sign_flip_p_is_exact():
    assert build_readme.sign_flip_p([1, 1, 1]) == 0.25
    assert build_readme.sign_flip_p([3, -3]) == 1.0
    assert build_readme.sign_flip_p([0, 0]) == 1.0
    assert build_readme.sign_flip_p([2, 1]) == 0.5


def test_the_out_of_fold_file_must_be_of_this_train_split():
    try:
        score_offline.cascade_threshold([{"task_id": "a", "p_max": 1}], ["b"], 0.2)
    except ValueError:
        return
    raise AssertionError("accepted")


def test_cost_from_measured_use(tmp_path):
    log = tmp_path / "log"
    log.mkdir()
    (log / "release.json").write_text(json.dumps({"gate": {"n": 200}}), encoding="utf-8")
    (log / "inference-log.jsonl").write_text("{}\n" * 600, encoding="utf-8")
    args = ["--release-log", str(log), "--billed-ms", "100", "--stored-bytes", "1000000000",
            "--log-bytes", "0", "--storage-usd-gb-month", "0.3", "--logs-usd-gb-month", "0.5"]
    assert cost.main(args, tmp_path / "results") == 0
    found = json.loads((tmp_path / "results" / "detail" / "b17-cost.json").read_text(encoding="utf-8"))
    assert found["basis"]["requests"] == 800
    assert found["usd_per_release"] == f"{800 * (0.1 * 0.0000166667 + 2e-7):.6f}"
    assert found["usd_per_idle_day"] == f"{(0.2 + 0.3) / 30:.6f}"
    assert "USD (estimate" in build_readme.measured_rows(tmp_path / "results")


def test_detectable_differences_and_paired_interval():
    plan = planfile.load_plan()
    assert "4.5 to 6.0 points on 1,000 tasks" in build_readme.detectable_line(plan)
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert build_readme.replace_detectable(readme, plan) == readme
    plan["scoreboard"]["detectable_difference_points"]["n_200"] = [1, 2, 3]
    with pytest.raises(ValueError):
        build_readme.detectable_line(plan)
    assert build_readme.paired_points([1, 0, 0, -1]).startswith("95 % t interval -")
