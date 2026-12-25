"""Constants of the data-generating process and the document written to dgp.yaml.

Classes, priors, services, prototypes and confuser probabilities are copied from the `triage` family of
Brief 16 (not imported). The noise is the stream family's own: one sd S per feature.
"""

import json
import math

CLASSES = ("cpu_saturation", "memory_leak", "crash_loop", "error_burst", "latency_regression", "queue_lag")
UNSEEN = "unseen"
PRIORS = (0.30, 0.22, 0.18, 0.14, 0.10, 0.06)
SERVICES = ("api", "auth", "billing", "catalog", "checkout", "gateway", "search", "worker")
SIGNALS = tuple(f"x_{i:02d}" for i in range(1, 11))
FINGERPRINTS = tuple(f"f_{i:02d}" for i in range(1, 7))
# x_01 CPU use, x_02 memory use, x_03 restarts, x_04 error rate, x_05 latency p95, x_06 queue lag,
# x_07 memory growth, x_08 CPU throttling, x_09 error log volume, x_10 throughput.
PROTOTYPES = (
    (3.0, 0.4, 0.0, 0.3, 1.6, 0.8, 0.0, 2.6, 0.2, -0.6),
    (0.4, 2.8, 1.0, 0.3, 0.8, 0.2, 2.8, 0.0, 0.4, -0.3),
    (0.0, 0.6, 3.2, 1.6, 0.4, 0.6, 0.4, 0.0, 1.8, -1.4),
    (0.3, 0.1, 0.4, 3.0, 0.8, 0.2, 0.0, 0.0, 2.6, -0.6),
    (0.6, 0.3, 0.0, 0.5, 3.0, 1.2, 0.0, 0.4, 0.3, -0.9),
    (0.3, 0.3, 0.1, 0.3, 1.2, 3.2, 0.0, 0.1, 0.2, -1.6),
)
UNSEEN_PROTOTYPE = (-2.0, 0.2, 0.0, 1.0, 2.0, 0.2, 0.0, 0.0, -1.5, -3.5)
# Row: true class. Column: confuser, in the order of CLASSES.
CONFUSERS = (
    (0.0, 0.10, 0.05, 0.05, 0.50, 0.30),
    (0.25, 0.0, 0.50, 0.05, 0.15, 0.05),
    (0.05, 0.35, 0.0, 0.50, 0.05, 0.05),
    (0.05, 0.05, 0.50, 0.0, 0.35, 0.05),
    (0.35, 0.05, 0.05, 0.20, 0.0, 0.35),
    (0.25, 0.05, 0.05, 0.10, 0.55, 0.0),
)
SIGNAL_WORDS = ("CPU use", "memory use", "restarts", "error rate", "p95 response time", "backlog age",
                "memory growth", "CPU throttling", "error log volume", "throughput")

NOISE_SD = 0.80
NOISE_GRID = (0.70, 0.75, 0.80, 0.85, 0.90)
MAX_CONFUSER_WEIGHT = 0.5
AMBIGUOUS_P = 0.05
LABEL_NOISE_P = 0.05
DIFFICULTY_GRID = 200
SUMMARY_THRESHOLD = 1.0
SUMMARY_SIGNALS = 2
START = "2027-01-04T00:00:00Z"
REFERENCE_DAYS_BEFORE = 100
ROW_STEP_SECONDS = 432

DRIFT_TYPES = ("covariate_shift", "gradual_ramp", "broken_feature", "class_mix", "concept_swap",
               "unseen_class")
SIZES = {
    "covariate_shift": (0.5, "sd"),
    "gradual_ramp": (0.05, "sd_per_batch"),
    "broken_feature": (0.3, "share_zero"),
    "class_mix": (0.5, "share_largest_class"),
    "concept_swap": (0.24, "share_swapped"),
    "unseen_class": (0.2, "share_unseen"),
}
CHANNEL_TYPES = ("covariate_shift", "gradual_ramp", "broken_feature")
SWAPPED = ("error_burst", "latency_regression")
BROKEN_ROWS = 60
UNSEEN_ROWS = 40
CLASS_MIX_PRIORS = (0.50,) + tuple(p * 0.5 / 0.7 for p in PRIORS[1:])

# E[w] and E[w^2] of the confuser weight: 0.05 at 0.5, else 0.5 * Beta(2,2).
MEAN_W = AMBIGUOUS_P * MAX_CONFUSER_WEIGHT + (1 - AMBIGUOUS_P) * MAX_CONFUSER_WEIGHT * 0.5
MEAN_W2 = AMBIGUOUS_P * MAX_CONFUSER_WEIGHT ** 2 + (1 - AMBIGUOUS_P) * MAX_CONFUSER_WEIGHT ** 2 * 0.3


def feature_sd(noise_sd=NOISE_SD):
    """Standard deviation of each x_ over the in-control mixture, from the first two moments."""
    result = []
    for j in range(10):
        first = second = 0.0
        for c in range(6):
            for k in range(6):
                q = PRIORS[c] * CONFUSERS[c][k]
                a, b = PROTOTYPES[c][j], PROTOTYPES[k][j]
                first += q * ((1 - MEAN_W) * a + MEAN_W * b)
                second += q * ((1 - 2 * MEAN_W + MEAN_W2) * a * a + 2 * (MEAN_W - MEAN_W2) * a * b
                               + MEAN_W2 * b * b)
        result.append(round(math.sqrt(second + noise_sd ** 2 - first ** 2), 6))
    return tuple(result)


def document_bytes(taskset_id, root_seed, layout, noise_sd=NOISE_SD):
    """dgp.yaml: a comment line and a JSON body (JSON is valid YAML), so no YAML library is needed."""
    body = {
        "family": "stream",
        "taskset_id": taskset_id,
        "public_seed": root_seed,
        "classes": list(CLASSES),
        "priors": list(PRIORS),
        "services": list(SERVICES),
        "prototypes": {**{c: list(p) for c, p in zip(CLASSES, PROTOTYPES)}, UNSEEN: list(UNSEEN_PROTOTYPE)},
        "confuser_probabilities": {c: list(p) for c, p in zip(CLASSES, CONFUSERS)},
        "difficulty": {"distribution": "beta", "a": 2, "b": 2, "max_confuser_weight": MAX_CONFUSER_WEIGHT},
        "ambiguous": {"probability": AMBIGUOUS_P, "confuser_weight": MAX_CONFUSER_WEIGHT},
        "label_noise": {"probability": LABEL_NOISE_P, "replacement": "uniform over the five other classes"},
        "signal_noise": {"sd": noise_sd},
        "feature_sd": list(feature_sd(noise_sd)),
        "fingerprint": {"sd": 1.0},
        "time": {"start": START, "reference_days_before": REFERENCE_DAYS_BEFORE, "batch": "one day",
                 "row_step_seconds": ROW_STEP_SECONDS, "duration_minutes": [3, 60]},
        "summary": {"threshold": SUMMARY_THRESHOLD, "signals_named": SUMMARY_SIGNALS,
                    "words": list(SIGNAL_WORDS),
                    "template": "<service>: <words above and/or below> baseline for <n> minutes"},
        "drift_types": {t: {"size": SIZES[t][0], "size_unit": SIZES[t][1]} for t in DRIFT_TYPES},
        "swapped_classes": list(SWAPPED),
        "class_mix_priors": [round(p, 6) for p in CLASS_MIX_PRIORS],
        "layout": layout,
        "bayes_p": {"definition": "largest posterior probability of label_observed given x and the "
                                  "injection active in the batch", "difficulty_grid": DIFFICULTY_GRID,
                    "decimals": 4},
    }
    head = "# Truth of the data-generating process. No system under test may read this file.\n"
    return (head + json.dumps(body, indent=2) + "\n").encode("utf-8")
