import json
import re
import shutil
from xml.etree import ElementTree

import pytest

from tools import figures

SIM = "sim/calibrations-v1.json"
REPORT = "results/detail/calibration-report-v1.json"
DRILL = "results/detail/b18-drill.json"


def put(root, path, value):
    file = root / path
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(json.dumps(value), encoding="utf-8")


def report(source="sim"):
    return {
        "schema": "b18-calibration-report/v1", "source": source, "n": 10,
        "wrong_means": "pred differs from label_observed, or the task is ambiguous",
        "risk_coverage": [{"cutoff": 1.9, "m": 4, "k": 0, "coverage": 0.4, "risk": 0.0},
                          {"cutoff": None, "m": 10, "k": 3, "coverage": 1.0, "risk": 0.3}],
        "cutoffs": [{"cutoff": 2.0, "m": 0, "k": 0}, {"cutoff": 1.9, "m": 4, "k": 0}],
    }


def stream(kind, status="complete", alarm=None):
    return {"stream_id": f"{kind}-0000", "kind": kind, "status": status,
            "swap_after": 500 if kind == "drill" else None, "alarm_seq": alarm,
            "alarm_audit": None if alarm is None else 311, "audited": 320, "audited_wrong": 40,
            "automated_after_alarm": 0 if alarm is None else 250}


@pytest.fixture
def root(tmp_path):
    (tmp_path / "sim").mkdir()
    shutil.copy(figures.BRIEF / SIM, tmp_path / SIM)
    return tmp_path


def names(root):
    return sorted(path.name for path in (root / "figures").glob("*.svg"))


def words(svg):
    return " | ".join(ElementTree.fromstring(svg).itertext())


def test_missing_inputs_give_not_run_and_no_figure(root, capsys):
    assert figures.main([], root) == 0
    assert names(root) == ["target-breaks.svg"]
    assert capsys.readouterr().out.count("not run") == 2


def test_committed_figures_are_current():
    assert figures.main(["--check"]) == 0


def test_check_finds_changes_crlf_missing_and_orphan(root):
    assert figures.main(["--check"], root) == 1
    assert figures.main([], root) == 0
    assert figures.main(["--check"], root) == 0
    target = root / "figures" / "target-breaks.svg"
    good = target.read_bytes()
    assert b"\r" not in good
    target.write_bytes(good.replace(b"\n", b"\r\n"))
    assert figures.main(["--check"], root) == 1
    target.write_bytes(good)
    (root / "figures" / "risk-coverage.svg").write_bytes(b"<svg/>")
    assert figures.main(["--check"], root) == 1


def test_simulation_figure_prints_the_counts_of_the_file(root):
    data = json.loads((root / SIM).read_text(encoding="utf-8"))
    shown = words(figures.simulation_figure(data))
    for row in data["rows"]:
        for key in ("n_violation", "n_naive_violation"):
            assert f"{row[key]:,} of {row['runs']:,}" in shown
    assert "Source: sim" in shown
    with pytest.raises(ValueError):
        figures.simulation_figure(data | {"source": "measured"})


@pytest.mark.parametrize("source", ["sim", "measured"])
def test_risk_figure(root, source):
    put(root, REPORT, report(source))
    assert figures.main([], root) == 0
    shown = words((root / "figures" / "risk-coverage.svg").read_text(encoding="utf-8"))
    assert f"Source: {source}" in shown
    assert "automated 0 of 10, not drawn" in shown and "errors 0 of 4" in shown
    assert ("stand-in" in shown) == (source == "sim")


def test_unknown_source_is_refused():
    with pytest.raises(ValueError):
        figures.risk_figure(report("guess"))


def test_drill_figure_takes_the_first_finished_stream_of_each_kind(root):
    early = stream("drill", status="aborted")
    put(root, DRILL, {"streams": [early, stream("control"), stream("drill", alarm=640)]})
    assert figures.main([], root) == 0
    shown = words((root / "figures" / "drill-streams.svg").read_text(encoding="utf-8"))
    assert "Source: measured" in shown and "does not hold the path" in shown
    assert "alarm at position 640 (audited decision 311)" in shown and "no alarm" in shown
    assert "swap after 500" in shown and "1000" in shown


def test_drill_without_both_kinds_is_not_run(root, capsys):
    put(root, DRILL, {"streams": [stream("drill", alarm=640)]})
    assert figures.main([], root) == 0
    assert "drill-streams.svg" not in names(root)
    assert "drill-streams.svg: not run" in capsys.readouterr().out


def test_output_is_deterministic(root):
    put(root, REPORT, report())
    assert figures.build(root) == figures.build(root)


def test_x_is_the_x_of_the_plan():
    plan = (figures.BRIEF / "plan" / "analysis-plan-v1.yaml").read_text(encoding="utf-8")
    assert float(re.search(r"^  x: ([0-9.]+)", plan, re.MULTILINE).group(1)) == figures.X
