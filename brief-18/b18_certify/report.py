"""Calibration report of the model leg. It describes; it gates nothing.

The probability is `p_max`, never the score of the certificate, which adds 1 when the rules agree.
Two notions of "wrong" are used and named in the output:
- reliability, ECE and Brier score: the class differs from `label_observed`;
- risk-coverage: the error of the certificate, which also counts every ambiguous task as wrong.
"""

import hashlib

import numpy as np

from b18_certify.errors import task_errors
from b18_certify.score import model_scores
from b18_certify.stats import cp_interval

N_BINS = 10
RESAMPLES = 2_000
ROOT_SEED = 20270101
# ECE of a perfectly calibrated model as printed in BRIEF.md, step 6, by number of tasks.
BRIEF_REFERENCE_ECE = {1000: 0.022, 200: 0.050, 100: 0.070}


def _rng(purpose: str) -> np.random.Generator:
    key = "/".join([str(ROOT_SEED), "report", "b18-calibration", purpose, "0"]).encode()
    seed = int.from_bytes(hashlib.sha256(key).digest()[:8], "big")
    return np.random.Generator(np.random.PCG64(seed))


def _checked(p, correct):
    p, correct = np.asarray(p, dtype=float), np.asarray(correct, dtype=bool)
    if p.ndim != 1 or p.shape != correct.shape or not len(p):
        raise ValueError("p and correct must be two equally long, non-empty lists")
    if not np.all((p >= 0) & (p <= 1)):
        raise ValueError("p must lie between 0 and 1: pass p_max, not the score")
    return p, correct


def _bin_index(p):
    # The rounding keeps values such as 0.7 in the bin that starts there; 1.0 is in the last bin.
    return np.minimum(np.round(p * N_BINS, 9).astype(int), N_BINS - 1)


def ece(p, correct) -> float:
    """Expected calibration error with ten bins of equal width."""
    p, correct = _checked(p, correct)
    gaps = np.bincount(_bin_index(p), weights=p - correct, minlength=N_BINS)
    return float(np.abs(gaps).sum() / len(p))


def reference_ece(p, draws: int = RESAMPLES) -> dict:
    """Mean and 95th percentile of the ECE if these very probabilities were perfectly calibrated."""
    p, _ = _checked(p, np.zeros(len(p), dtype=bool))
    correct = _rng("reference-ece").random((draws, len(p))) < p
    one_hot = np.eye(N_BINS)[_bin_index(p)]
    values = np.abs((p - correct) @ one_hot).sum(axis=1) / len(p)
    return {"mean": float(values.mean()), "p95": float(np.quantile(values, 0.95)), "draws": draws}


def reliability_table(p, correct) -> list:
    p, correct = _checked(p, correct)
    index = _bin_index(p)
    rows = []
    for b in range(N_BINS):
        inside = index == b
        n, k = int(inside.sum()), int(correct[inside].sum())
        low, high = cp_interval(k, n) if n else (None, None)
        rows.append({"from": b / N_BINS, "to": (b + 1) / N_BINS, "n": n, "correct": k,
                     "mean_p": float(p[inside].mean()) if n else None, "low": low, "high": high})
    return rows


def brier(p, correct, resamples: int = RESAMPLES) -> dict:
    """Brier score of the top class with a percentile bootstrap over tasks."""
    p, correct = _checked(p, correct)
    loss = (p - correct) ** 2
    rng = _rng("brier-bootstrap")
    means = [loss[rng.integers(0, len(loss), len(loss))].mean() for _ in range(resamples)]
    low, high = np.quantile(means, [0.025, 0.975])
    return {"value": float(loss.mean()), "low": float(low), "high": float(high),
            "resamples": resamples}


def risk_coverage(scores, wrong) -> list:
    """One point per distinct score, from strict to loose; tied tasks pass together.

    The cut-off is None for tasks without a usable score, which no cut-off automates.
    """
    scores, wrong = np.asarray(scores, dtype=float), np.asarray(wrong, dtype=bool)
    order = np.argsort(-scores, kind="stable")
    ranked, errors = scores[order], np.cumsum(wrong[order])
    last = np.flatnonzero(np.append(ranked[1:] != ranked[:-1], True))
    n = len(scores)
    return [{"cutoff": float(ranked[i]) if np.isfinite(ranked[i]) else None,
             "m": int(i + 1), "k": int(errors[i]),
             "coverage": float((i + 1) / n), "risk": float(errors[i] / (i + 1))} for i in last]


def calibration_report(prediction_rows, labels_by_id, cutoffs=()) -> dict:
    """The whole report for the arms `model` and `rules` on one set of tasks."""
    prediction_rows = list(prediction_rows)
    model = {}
    for row in prediction_rows:
        if row["arm"] != "model":
            continue
        if row["task_id"] in model:
            raise ValueError(f"two model rows for task {row['task_id']}: the unit is the task")
        model[row["task_id"]] = row
    ids = sorted(model)
    # A task without a probability stays in risk-coverage and is counted, not dropped in silence.
    with_p = [i for i in ids if model[i]["p_max"] is not None]
    p = [model[i]["p_max"] for i in with_p]
    correct = [model[i]["pred"] == labels_by_id[i]["label_observed"] for i in with_p]
    by_score = model_scores(prediction_rows)
    by_error = task_errors(list(model.values()), labels_by_id)
    scores = np.array([by_score[i] for i in ids], dtype=float)
    wrong = np.array([by_error[i] for i in ids], dtype=bool)
    marks = [{"cutoff": c, "m": int((scores >= c).sum()), "k": int((wrong & (scores >= c)).sum())}
             for c in cutoffs]
    return {
        "schema": "b18-calibration-report/v1",
        "n": len(ids),
        "n_without_p": len(ids) - len(with_p),
        "correct_means": "pred equals label_observed",
        "wrong_means": "pred differs from label_observed, or the task is ambiguous",
        "reliability": reliability_table(p, correct),
        "ece": ece(p, correct),
        "ece_reference": reference_ece(p),
        "ece_reference_brief": {str(n): v for n, v in BRIEF_REFERENCE_ECE.items()},
        "brier": brier(p, correct),
        "risk_coverage": risk_coverage(scores, wrong),
        "cutoffs": marks,
    }


def render(report: dict, source: str) -> str:
    """Markdown text of the report. `source` is `sim`, `measured` or `real`."""
    if source not in ("sim", "measured", "real"):
        raise ValueError(f"unknown source: {source}")
    n = report["n"]
    nearest = min(BRIEF_REFERENCE_ECE, key=lambda size: abs(size - n))
    ref, score = report["ece_reference"], report["brier"]
    lines = [
        f"Source: `{source}`. {n} tasks, {report['n_without_p']} of them "
        "without a probability. Description, not a gate.",
        "",
        f"Correct means: {report['correct_means']}. Intervals: `cp_interval`, 95%.",
        "",
        "|p_max|Correct|Mean p_max|95% interval|",
        "|---|---|---|---|",
    ]
    for row in report["reliability"]:
        mean, interval = "-", "-"
        if row["n"]:
            mean = f"{row['mean_p']:.3f}"
            interval = f"{row['low']:.3f} to {row['high']:.3f}"
        lines.append(f"|{row['from']:.1f} to {row['to']:.1f}|{row['correct']} of {row['n']}"
                     f"|{mean}|{interval}|")
    lines += [
        "",
        f"ECE (ten bins of equal width): {report['ece']:.3f}. A perfectly calibrated model with "
        f"these probabilities gives {ref['mean']:.3f} on average and at most {ref['p95']:.3f} in "
        f"95 of 100 draws. The brief states {BRIEF_REFERENCE_ECE[nearest]:.3f} for "
        f"{nearest} tasks.",
        "",
        f"Brier score of the top class: {score['value']:.3f}, 95% interval {score['low']:.3f} to "
        f"{score['high']:.3f} (bootstrap over tasks, {score['resamples']} resamples).",
        "",
        f"Risk-coverage. Wrong means: {report['wrong_means']}.",
        "",
        "|Cut-off|Automated|Errors|",
        "|---|---|---|",
    ]
    lines += [f"|{c['cutoff']:.6f}|{c['m']} of {n}|{c['k']} of {c['m']}|"
              for c in report["cutoffs"]]
    return "\n".join(lines) + "\n"
