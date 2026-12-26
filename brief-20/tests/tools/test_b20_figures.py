"""The figures of the talk: equal to the committed files, "not run" without a result."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from xml.dom import minidom

BRIEF = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(BRIEF), str(BRIEF / "tools")]

import figures  # noqa: E402

MEASURED = {"fig1-layer.svg": "b20-verifier.ndjson",
            "fig2-agent-contrast.svg": "b20-agent-contrast.ndjson"}


def test_committed_figures_match_the_committed_files_and_parse():
    drawn = figures.render()
    for name, content in drawn.items():
        minidom.parseString(content.encode("utf-8"))
        assert "\r" not in content
        assert (BRIEF / "docs" / "figures" / name).read_bytes() == content.encode("utf-8"), name
    assert figures.render() == drawn


def test_a_figure_without_a_result_says_not_run(tmp_path):
    drawn = figures.render(tmp_path)
    for name in ("screening.svg", "mutants.svg", *MEASURED):
        assert ">not run<" in drawn[name], name
    # thirteen drills on two backends, only the expectations
    assert drawn["fig3-drills.svg"].count(">not run<") == 26


def test_figure_1_draws_counts_once_the_result_exists(tmp_path):
    (tmp_path / "results").mkdir()
    base = {"run_id": "r", "source": "sim", "plan_sha256": "p" * 64, "task_id": "t"}
    rows = [dict(base, arm="named_mistake", outcome="escalated"),
            dict(base, arm="reference", outcome="correct"),
            dict(base, arm="named_mistake_generic", outcome="wrong"),
            dict(base, arm="reference_generic", outcome="correct")]
    (tmp_path / "results" / MEASURED["fig1-layer.svg"]).write_text(
        "".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    drawn = figures.layer(tmp_path)
    assert "not run" not in drawn
    assert ">1 of 1<" in drawn and ">0 of 1<" in drawn


def test_mutant_counts_leave_out_discarded_attempts():
    rows = [{"task_id": "t", "type": "a", "status": "counted"},
            {"task_id": "t", "type": "a", "status": "discarded"}]
    assert figures.mutant_counts(rows, {"t": {"family": "f"}}) == {("f", "a"): 1}
