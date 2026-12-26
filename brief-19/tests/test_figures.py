"""Figures on hand-made result files in tmp_path; no stream of control_b or drift is replayed."""

import json
import os
import shutil
import xml.etree.ElementTree as ET

import pytest

from b19_score import aggregate, figures, planfile, score
from b19_score.stats import cp_bound

PLAN = planfile.load_plan()
COMMON = {"run_id": "b19-test", "plan_sha256": planfile.plan_sha256(PLAN), "config_hash": "c" * 64}
ONSET = 20


def alarms(split, drift_type, arm, i):
    if split == "control_b":
        return [(1, "x_01")] if arm == "data-drift" and i < 12 else []
    if (drift_type, arm) == ("covariate_shift", "data-drift") and i < 17:
        return [(ONSET + 1, "x_03")]
    if (drift_type, arm) == ("concept_swap", "accuracy"):
        return [(2, "error"), (ONSET + 3, "error")]
    return []


def results(root):
    """The three result files and the plan under ``root``."""
    rows, details = {"control_b": [], "drift": []}, []
    streams = [("control_b", None, i) for i in range(30)]
    streams += [("drift", t, i) for t in planfile.DRIFT_TYPES for i in range(20)]
    for number, (split, drift_type, i) in enumerate(streams):
        task_id = f"{number:016x}"
        channel = "x_03" if drift_type in aggregate.CHANNEL_TYPES else None
        injection = {"type": drift_type, "onset_batch": ONSET, "channel": channel} if drift_type else None
        for arm in score.ARMS:
            found = [{"batch": b, "channel": c} for b, c in alarms(split, drift_type, arm, i)]
            detail = score.score_stream(found, arm, injection)
            row = score.result_row(detail, task_id, COMMON)
            rows[split].append(row)
            details.append({**detail, "suite_id": row["suite_id"], "task_id": task_id,
                            "run_id": COMMON["run_id"], "plan_sha256": COMMON["plan_sha256"]})
    for name, content in zip(aggregate.RESULTS, (rows["control_b"], rows["drift"], details)):
        target = root / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes("".join(json.dumps(r) + "\n" for r in content).encode())
    target = root / planfile.PLAN_REL
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(figures.ROOT / planfile.PLAN_REL, target)
    return root


def texts(data):
    return [node.text for node in ET.fromstring(data).iter("{http://www.w3.org/2000/svg}text")]


def test_three_figures_hold_counts_budget_and_first_stream(tmp_path):
    written = figures.write(results(tmp_path))
    assert [p.name for p in written] == list(figures.FILES)
    detection, control, timeline = (texts(p.read_bytes()) for p in written)

    assert detection.count("17 of 20 *") == 1
    assert "20 of 20 *" in detection  # concept_swap, accuracy
    assert all("lower" in t for t in detection if t.startswith("lower"))
    assert f"12 of 1,800 (upper {cp_bound(12, 1800, side='upper'):.4f}); OVER" in control
    assert f"12 of 30 (upper {cp_bound(12, 30, side='upper'):.3f}); OVER" in control
    assert "budget 10" in control and "budget 8" in control
    assert any("not met" in t for t in control)

    first = f"{30 + 20 * planfile.DRIFT_TYPES.index('concept_swap'):016x}"
    assert any(t.startswith(f"Stream {first}:") for t in timeline)
    assert f"onset, batch {ONSET}" in timeline and "label delay: 3 batches" in timeline
    assert "detected, delay 4" in timeline and timeline.count("not detected within 5") == 2
    circles = list(ET.fromstring(written[2].read_bytes()).iter("{http://www.w3.org/2000/svg}circle"))
    assert [c.get("fill") for c in circles] == [figures.SURFACE, figures.BLUE]
    for found in (detection, control, timeline):
        assert any(t.startswith("Source: measured") for t in found)
        assert any(COMMON["plan_sha256"] in t for t in found)


def test_same_files_give_same_bytes(tmp_path):
    root = results(tmp_path)
    first = figures.build(root)
    assert figures.build(root) == first
    for path in figures.write(root):
        assert path.read_bytes() == first[path.name] and b"\r" not in first[path.name]


@pytest.mark.parametrize("gone", aggregate.RESULTS)
def test_refuses_while_a_result_file_is_missing(tmp_path, gone):
    os.remove(results(tmp_path) / gone)
    with pytest.raises(figures.FigureError, match="results do not exist yet"):
        figures.write(tmp_path)
    assert not (tmp_path / figures.FIGURE_DIR).exists()


def test_refuses_an_incomplete_file(tmp_path):
    path = results(tmp_path) / aggregate.RESULTS[0]
    path.write_bytes(b"".join(path.read_bytes().splitlines(keepends=True)[:-1]))
    with pytest.raises(figures.FigureError, match="do not give the figures"):
        figures.write(tmp_path)
    assert not (tmp_path / figures.FIGURE_DIR).exists()
