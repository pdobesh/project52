"""Handler of the probe function rl-ds-probe-lambda (brief-19/probe.yaml, p5-lambda-package).

It runs one drill run's worth of the monitor's arithmetic on synthetic data made from a fixed seed: the
reference of 20,000 x 10 read from JSON text and 60 batches of 200 NDJSON rows, each with 10
Kolmogorov-Smirnov and 2 chi-square tests. It calls no AWS service and imports nothing from b19_*.

probe_ds.py keeps of the answer only StatusCode, FunctionError and the REPORT line of the log. The go
limits of the item are therefore enforced here: a missed limit raises, and the call has a FunctionError.
"""

import json
import platform
import resource
import time

_STARTED = time.perf_counter()

import numpy as np  # noqa: E402 - the import is timed
import scipy  # noqa: E402
from scipy.stats import chi2, kstwo  # noqa: E402

IMPORT_SECONDS = time.perf_counter() - _STARTED

SEED = 19
N_REFERENCE = 20_000
N_FEATURES = 10
N_BATCHES = 60
BATCH_SIZE = 200
N_SERVICES = 8
EXPECTED_TESTS = 720
MAX_RSS_MB = 768
MAX_SECONDS = 150
FEATURES = tuple(f"x_{i:02d}" for i in range(1, N_FEATURES + 1))


def peak_rss_mb():
    """Largest resident size of this process so far; Linux reports ru_maxrss in KiB."""
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024


def _reference(rng):
    # Through JSON text, like reference-summary-v1.json: the parsed lists are part of the peak memory.
    text = json.dumps({name: np.sort(rng.standard_normal(N_REFERENCE)).tolist() for name in FEATURES})
    parsed = json.loads(text)
    return {name: np.asarray(parsed[name], dtype=np.float64) for name in FEATURES}


def _batches(rng, n_batches):
    """The batches as NDJSON bytes, all held at once."""
    out = []
    for batch in range(n_batches):
        values = rng.standard_normal((BATCH_SIZE, N_FEATURES)).tolist()
        services = rng.integers(0, N_SERVICES, BATCH_SIZE).tolist()
        lines = (
            json.dumps({"request_id": f"r-{batch:02d}-{i:03d}", "service": f"s{services[i]}",
                        **dict(zip(FEATURES, values[i]))})
            for i in range(BATCH_SIZE)
        )
        out.append("\n".join(lines).encode("utf-8"))
    return out


def _ks_p_value(reference, values):
    """Two-sample KS distance and its asymptotic p-value, as the monitor computes them."""
    batch = np.sort(values)
    n, m = len(batch), len(reference)
    right = np.searchsorted(batch, batch, side="right") / n - np.searchsorted(reference, batch, side="right") / m
    left = np.searchsorted(reference, batch, side="left") / m - np.searchsorted(batch, batch, side="left") / n
    distance = max(float(right.max()), float(left.max()), 0.0)
    return float(kstwo.sf(distance, round(n * m / (n + m))))


def _chi2_p_value(observed, expected):
    statistic = float(np.sum((observed - expected) ** 2 / expected))
    return float(chi2.sf(statistic, len(observed) - 1))


def _batch_tests(raw, reference):
    """The p-values of one batch: 10 KS, one of the service mix, one of the share of zeros."""
    rows = [json.loads(line) for line in raw.splitlines()]
    p_values = [_ks_p_value(reference[name], np.array([row[name] for row in rows])) for name in FEATURES]
    services = np.bincount([int(row["service"][1:]) for row in rows], minlength=N_SERVICES)
    p_values.append(_chi2_p_value(services, np.full(N_SERVICES, len(rows) / N_SERVICES)))
    cells = len(rows) * N_FEATURES
    zeros = sum(row[name] == 0.0 for row in rows for name in FEATURES)
    # As in the monitor, the reference share of zeros is at least 5 cells.
    p_values.append(_chi2_p_value(np.array([zeros, cells - zeros]), np.array([5.0, cells - 5.0])))
    return p_values


def run(n_batches=N_BATCHES):
    """The workload alone, with its measurements and without a limit."""
    started = time.perf_counter()
    rng = np.random.default_rng(SEED)
    reference = _reference(rng)
    p_values = [p for raw in _batches(rng, n_batches) for p in _batch_tests(raw, reference)]
    if not all(0.0 <= p <= 1.0 for p in p_values):
        raise ValueError("a p-value is outside [0, 1]")
    return {
        "python": platform.python_version(),
        "numpy": np.__version__,
        "scipy": scipy.__version__,
        "tests": len(p_values),
        "import_seconds": round(IMPORT_SECONDS, 3),
        "compute_seconds": round(time.perf_counter() - started, 3),
        "peak_rss_mb": round(peak_rss_mb(), 1),
    }


def missed_limits(report):
    """Which go conditions of the probe item the measurements do not meet."""
    missed = []
    if report["tests"] != EXPECTED_TESTS:
        missed.append("tests")
    if report["peak_rss_mb"] > MAX_RSS_MB:
        missed.append("peak_rss_mb")
    # The import counts in every call, also in a warm one: the stricter reading of the limit.
    if report["import_seconds"] + report["compute_seconds"] > MAX_SECONDS:
        missed.append("seconds")
    return missed


def lambda_handler(event, context):
    report = run()
    print(json.dumps(report, sort_keys=True))
    missed = missed_limits(report)
    if missed:
        raise RuntimeError(f"probe limits missed: {', '.join(missed)}")
    return report
