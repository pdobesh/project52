import json
from pathlib import Path

import numpy as np
import pytest

from b18_certify import report
from sim.calibrations import separation

STUB = Path(__file__).resolve().parents[1] / "fixtures" / "stub"


def posterior(rng, n, accuracy=0.85, auroc=0.85):
    """Perfectly calibrated probabilities of the two-normal model."""
    d = separation(auroc)
    s = rng.standard_normal(n) + np.where(rng.random(n) < accuracy, d, 0.0)
    odds = accuracy / (1 - accuracy) * np.exp(d * s - d * d / 2)
    return odds / (1 + odds)


def row(task_id, pred, p_max, arm="model", trial_no=1):
    return {"arm": arm, "task_id": task_id, "pred": pred, "p_max": p_max, "trial_no": trial_no,
            "taskset_sha256": "0" * 64, "model_id": arm, "artefact_sha256": None}


def label(name, ambiguous=False):
    return {"label_observed": name, "ambiguous": ambiguous}


def test_hand_example():
    p, correct = [0.85] * 4, [True, True, True, False]
    assert report.ece(p, correct) == pytest.approx(0.10)
    assert report.brier(p, correct)["value"] == pytest.approx(0.1975)
    table = report.reliability_table(p, correct)
    assert [(r["n"], r["correct"]) for r in table if r["n"]] == [(4, 3)]
    assert table[0]["low"] is None


def test_bin_edges():
    table = report.reliability_table([1.0, 0.3, 0.7], [True, True, True])
    assert [i for i, r in enumerate(table) if r["n"]] == [3, 7, 9]


@pytest.mark.parametrize("n,expected,tolerance", [(1000, 0.022, 0.003), (200, 0.047, 0.005),
                                                  (100, 0.066, 0.007)])
def test_reference_ece_of_a_perfect_model(n, expected, tolerance):
    rng = np.random.Generator(np.random.PCG64(n))
    values = [report.reference_ece(posterior(rng, n), draws=50)["mean"] for _ in range(40)]
    assert np.mean(values) == pytest.approx(expected, abs=tolerance)


def test_positive_control_overconfident_model_stands_out():
    rng = np.random.Generator(np.random.PCG64(7))
    p = posterior(rng, 1000)
    correct = rng.random(1000) < p
    assert report.ece(p, correct) < report.reference_ece(p)["p95"]
    claimed = np.minimum(p + 0.10, 1.0)
    assert report.ece(claimed, correct) > report.reference_ece(claimed)["p95"]


def test_bootstrap_repeats():
    p, correct = [0.9, 0.6, 0.8, 0.7], [True, False, True, True]
    first = report.brier(p, correct)
    assert first == report.brier(p, correct)
    assert first["low"] <= first["value"] <= first["high"]


def test_risk_coverage_keeps_ties_together():
    points = report.risk_coverage([1.9, 0.8, 0.8, 0.5], [False, True, False, True])
    assert [(q["m"], q["k"]) for q in points] == [(1, 0), (3, 1), (4, 2)]
    assert points[-1]["coverage"] == 1.0


def test_score_instead_of_probability_is_refused():
    with pytest.raises(ValueError):
        report.ece([1.85], [True])


def test_two_rows_for_one_task_are_refused():
    rows = [row("a", "cpu_saturation", 0.9), row("a", "cpu_saturation", 0.9, trial_no=2),
            row("a", "cpu_saturation", None, arm="rules")]
    with pytest.raises(ValueError, match="unit is the task"):
        report.calibration_report(rows, {"a": label("cpu_saturation")})


def test_ambiguous_counts_only_in_risk_coverage():
    rows = [row("a", "crash_loop", 0.9), row("a", "crash_loop", None, arm="rules"),
            row("b", "crash_loop", 0.8), row("b", "queue_lag", None, arm="rules")]
    labels = {"a": label("crash_loop", ambiguous=True), "b": label("crash_loop")}
    result = report.calibration_report(rows, labels, cutoffs=[1.5, 0.1])
    assert sum(r["correct"] for r in result["reliability"]) == 2
    assert result["cutoffs"] == [{"cutoff": 1.5, "m": 1, "k": 1}, {"cutoff": 0.1, "m": 2, "k": 1}]


def test_task_without_probability_is_counted():
    rows = [row("a", "crash_loop", 0.9), row("a", "crash_loop", None, arm="rules"),
            row("b", "abstain", None), row("b", "queue_lag", None, arm="rules")]
    labels = {"a": label("crash_loop"), "b": label("crash_loop")}
    result = report.calibration_report(rows, labels, cutoffs=[0.5])
    assert (result["n"], result["n_without_p"]) == (2, 1)
    assert result["risk_coverage"][-1] == {"cutoff": None, "m": 2, "k": 1, "coverage": 1.0,
                                           "risk": 0.5}
    json.dumps(result, allow_nan=False)
    assert "2 tasks, 1 of them without a probability" in report.render(result, "sim")


def test_report_on_the_stub():
    if not (STUB / "predictions.ndjson").is_file():
        pytest.skip("the stub does not exist yet")

    def read(name):
        lines = (STUB / name).read_text(encoding="utf-8").splitlines()
        return [json.loads(line) for line in lines if line]

    labels = {r["task_id"]: r for r in read("labels.ndjson")}
    predictions = [r for r in read("predictions.ndjson") if r["task_id"] in labels]
    result = report.calibration_report(predictions, labels, cutoffs=[1.0, 0.0])
    json.dumps(result)
    assert result["n"] == len(labels) == 60
    assert sum(r["n"] for r in result["reliability"]) == 60
    assert result["cutoffs"][-1]["m"] == 60
    assert result["risk_coverage"][-1]["k"] == result["cutoffs"][-1]["k"]
    text = report.render(result, "sim")
    assert "Source: `sim`" in text and "0.070 for 100 tasks" in text
    with pytest.raises(ValueError):
        report.render(result, "mixed")
