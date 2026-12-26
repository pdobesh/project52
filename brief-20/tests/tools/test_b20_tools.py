"""The tools of ``ci/offline.sh`` against the frozen set. Nothing is run in the sandbox here."""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

BRIEF = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(BRIEF), str(BRIEF / "tools")]

import make_tables  # noqa: E402
import replay  # noqa: E402
import stage_sets  # noqa: E402

FROZEN = BRIEF / "fixtures" / "labsim" / "v1" / "analysis-v1"


def ndjson(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


def test_replay_would_record_the_scripts_of_every_frozen_question():
    pairs = replay.pairs_to_record(FROZEN, [])
    tasks = {r["task_id"] for r in ndjson(FROZEN / "tasks.ndjson")}
    assert {task for task, _ in pairs} == tasks
    assert {digest for _, digest in pairs} <= set(replay.programs())
    # reference and naive of each question; one pair when the two files of a family are equal
    assert len(tasks) <= len(pairs) <= 2 * len(tasks)


def test_replay_counts_a_changed_and_a_missing_result():
    row = {"task_id": "t", "code_sha256": "c", "exit_status": "ok", "result_vars_sha256": "r"}
    other = dict(row, task_id="u")
    assert replay.compare([row, other], [row, other]) == (2, 2)
    assert replay.compare([row, other], [dict(row, result_vars_sha256="x")]) == (0, 2)


def test_replay_names_a_difference_and_never_records_a_timeout():
    row = {"task_id": "t", "code_sha256": "c" * 64, "exit_status": "ok", "result_vars_sha256": "r"}
    late = dict(row, exit_status="timeout", result_vars_sha256=None)
    assert replay.differences([row], [row]) == []
    assert "recorded ok, now timeout" in replay.differences([row], [late])[0]
    assert replay.unrecordable([row, late]) == [late]


def test_table_2_reads_the_labels_of_the_frozen_set():
    labels = make_tables.labels_of(FROZEN / "labels.ndjson")
    tasks = {q: {1: {"outcome": "correct", "violation": False}} for q in labels}
    counts = make_tables.arm_counts(tasks, labels, None, 1)
    assert (counts["n"], counts["trap_questions"], counts["nulls"]) == (100, 72, 14)


def test_the_staged_copy_of_the_frozen_set_holds_no_labels(tmp_path):
    target = tmp_path / "frozen"
    count = stage_sets.copy_set(FROZEN, target)
    files = sorted(p.relative_to(target).as_posix() for p in target.rglob("*") if p.is_file())
    assert [f for f in files if not f.startswith("data/")] == ["SHA256SUMS", "tasks.ndjson"]
    assert len(files) == count + 2
    listed = dict(line.split("  ", 1)[::-1] for line in
                  (target / "SHA256SUMS").read_text(encoding="utf-8").splitlines())
    for name in files:
        if name != "SHA256SUMS":
            assert hashlib.sha256((target / name).read_bytes()).hexdigest() == listed[name]


def test_the_screen_block_of_the_readme_comes_from_the_committed_files():
    block = make_tables.render_screen()
    readme = (BRIEF / "README.md").read_text(encoding="utf-8")
    marks = make_tables.SCREEN_BEGIN, make_tables.SCREEN_END
    assert make_tables.replace_block(readme, block, *marks) == readme
    assert "| `null_effect` | 15 | 1 (`reference_not_correct`) | 14 | 14 | 0 | 12 | 2 | 0 |" in block
    assert "counted 300, discarded 11" in block


def test_check_fails_when_a_screen_count_is_typed_over(tmp_path, monkeypatch):
    readme = (BRIEF / "README.md").read_text(encoding="utf-8")
    changed = readme.replace("| `collider` | 6 |", "| `collider` | 7 |")
    assert changed != readme
    (tmp_path / "README.md").write_text(changed, encoding="utf-8", newline="\n")
    screen, tables = make_tables.render_screen(), make_tables.render()
    monkeypatch.setattr(make_tables, "render_screen", lambda: screen)
    monkeypatch.setattr(make_tables, "render", lambda: tables)
    monkeypatch.setattr(make_tables, "ROOT", tmp_path)
    assert make_tables.main(["--check"]) == 1
    assert make_tables.main(["--write"]) == 0
    assert make_tables.main(["--check"]) == 0


def test_a_missing_screen_file_gives_not_run(tmp_path):
    text = make_tables.render_screen(tmp_path)
    assert text.count("not run.") == 2
