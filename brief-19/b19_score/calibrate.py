"""Calibration of the three monitors on `control_a`, one grid parameter per monitor.

There is no argument for a split or a path: rows come from `load`, which refuses every split but
`reference` and `control_a`. Batch statistics are computed once per batch with the monitor's
`batch_statistics`; only `decide` is repeated for the grid points.

Choice of the point (the grids run from strict to loose, A = alarm batches on control_a):
the middle of the run with A = target (the stricter of two middle points), else the loosest point
with A < target (`jump`); A above the target is never chosen.
"""

import json
import math
import subprocess
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path

import numpy as np
from scipy.special import ndtr
from scipy.stats import gamma

from b19_monitor import canonical, constants, monitor

from . import offline, train_standin
from .stats import cp_interval

TARGET_COUNT = 5
MAX_ALARMS = 10
MAX_STREAMS = 8
STREAM_BATCHES = constants.N_BATCHES
CUSUM_K = 0.5
ACCURACY_RISE = 0.10
BOOTSTRAP_DRAWS = 2000
ALLOWED_SPLITS = ("reference", "control_a")

DATA_J = tuple(range(-32, 33))
ACCURACY_H = tuple(round((1200 - 5 * i) / 100, 2) for i in range(221))

BRIEF = Path(__file__).resolve().parents[1]
PLAN_DIR = BRIEF / "plan"
STREAM_V1 = BRIEF / "fixtures" / "labsim" / "v1" / "stream-v1"
OUTPUTS = ("thresholds-v1.json", "calibration-v1.json", "calibration-log.ndjson")
# build_all writes these two just before calibrating.
INPUTS = ("standin-model-v1.json", "reference-summary-v1.json")


class CalibrationError(RuntimeError):
    pass


# --- rows ---------------------------------------------------------------------------------------

def load(split, index, taskset_id="stream-v1", folder=STREAM_V1):
    """Rows of one reference or control_a file set, verified against SHA256SUMS of the frozen set.

    `reference` gives (tasks, labels); `control_a` gives the list of batches of stream `index`.
    """
    if split not in ALLOWED_SPLITS:
        raise CalibrationError(f"calibration must not read the split {split!r}")
    from b19_stream import core, generate, layout

    if split == "control_a":
        if layout.split_of(index, taskset_id) != "control_a":
            raise CalibrationError("this stream is not in control_a")
        stem = layout.stream_id(taskset_id, index)
        batches = list(generate.generate_stream(taskset_id, index))
        tasks = [row for batch, _ in batches for row in batch]
        labels = [row for _, batch in batches for row in batch]
        result = batches
    else:
        stem = "reference"
        tasks, labels = generate.generate_reference(taskset_id)
        result = (tasks, labels)
    sums = {}
    for line in (Path(folder) / "SHA256SUMS").read_bytes().decode("utf-8").splitlines():
        digest, name = line.split("  ", 1)
        sums[name] = digest
    for kind, rows in (("tasks", tasks), ("labels", labels)):
        data = b"".join(core.dumps_line(row) for row in rows)
        if canonical.sha256_hex(data) != sums.get(f"data/{stem}.{kind}.ndjson"):
            raise CalibrationError(f"the rebuilt {split} {kind} differ from SHA256SUMS")
    return result


# --- grid ---------------------------------------------------------------------------------------

def _cusum_alarms(h, batches=STREAM_BATCHES, states=160):
    """Expected alarms of one one-sided CUSUM (k = 0.5) on N(0, 1), zero start, reset on alarm."""
    width = 2.0 * h / (2 * states - 1)
    centres = width * np.arange(states)
    upper = centres + width / 2.0
    upper[-1] = h
    cdf = ndtr(upper[None, :] - centres[:, None] + CUSUM_K)
    step = np.diff(cdf, axis=1, prepend=0.0)
    leave = 1.0 - cdf[:, -1]
    mass = np.zeros(states)
    mass[0] = 1.0
    total = 0.0
    for _ in range(batches):
        out = float(mass @ leave)
        mass = mass @ step
        mass[0] += out
        total += out
    return total


@lru_cache(maxsize=None)
def cusum_h(rate):
    """Limit at which the 20 one-sided CUSUMs give `rate` alarms per batch, to 4 places."""
    low, high = 3.0, 12.0

    def per_batch(h):
        return 2 * len(constants.FEATURES) * _cusum_alarms(h) / STREAM_BATCHES

    if not per_batch(high) <= rate <= per_batch(low):
        raise CalibrationError("no CUSUM limit between 3 and 12 for this rate")
    while high - low > 1e-6:
        middle = (low + high) / 2.0
        if per_batch(middle) > rate:
            low = middle
        else:
            high = middle
    return round((low + high) / 2.0, 4)


def level(j):
    return 0.003 * 2.0 ** (j / 8.0)


def grid(p0, p1):
    """Monitor -> list of (grid_index, limits), strictest first."""
    data, prediction = [], []
    for j in DATA_J:
        u = level(j)
        data.append((j, {"test_limit": round(-math.log(u / 24), 6), "cusum_limit": cusum_h(u / 2),
                         "cusum_k": CUSUM_K}))
        prediction.append((j, {"test_limit": round(-math.log(u / 2), 6)}))
    accuracy = [(i, {"cusum_limit": h, "p0": p0, "p1": p1}) for i, h in enumerate(ACCURACY_H)]
    return {"data-drift": data, "prediction-drift": prediction, "accuracy": accuracy}


# --- counting and choice ------------------------------------------------------------------------

def count_stream(batches, model, reference, points, taskset_id):
    """Alarm batches of one stream for every grid point: (monitor -> counts, monitor -> family counts).

    The monitors do not affect each other, so point i of all three grids runs in one `decide`.
    """
    size = max(len(p) for p in points.values())
    thresholds = [{"sha256": "calibration",
                   "monitors": {m: points[m][min(i, len(points[m]) - 1)][1] for m in constants.MONITORS}}
                  for i in range(size)]
    zero = {name: [0.0, 0.0] for name in constants.FEATURES}
    sums = [{"cusum": zero, "accuracy_sum": 0.0} for _ in range(size)]
    counts = {m: np.zeros(len(points[m]), dtype=np.int64) for m in constants.MONITORS}
    tests = {m: np.zeros(len(points[m]), dtype=np.int64) for m in constants.MONITORS}
    pending = []
    for batch_no, rows, label_rows in offline.scored_batches(batches, model, taskset_id):
        statistics = monitor.batch_statistics(batch_no, rows, label_rows, pending, reference)
        pending = statistics["pending"]
        for i in range(size):
            sums[i], alarms = monitor.decide(statistics, sums[i], thresholds[i], reference)
            for row in alarms:
                name = row["monitor"]
                if i < len(points[name]):
                    counts[name][i] += 1
                    tests[name][i] += row["detector"] in ("ks", "chi2")
    return counts, tests


def select(curve, target=TARGET_COUNT):
    """(index into the grid, selection, edge) from A over the grid, strictest first."""
    curve = [int(a) for a in curve]
    if any(b < a for a, b in zip(curve, curve[1:])):
        raise CalibrationError("the alarm count is not monotone over the grid")
    hits = [i for i, a in enumerate(curve) if a == target]
    if hits:
        edge = hits[0] == 0 or hits[-1] == len(curve) - 1
        return hits[(len(hits) - 1) // 2], "plateau", edge
    if curve[0] > target:
        raise CalibrationError("too many alarms already at the strictest point")
    if curve[-1] < target:
        raise CalibrationError("too few alarms even at the loosest point")
    return max(i for i, a in enumerate(curve) if a < target), "jump", False


def pass_probability(rate, streams=30, batches=STREAM_BATCHES):
    """(rule_alarms, rule_streams, both) for independent batches with a known alarm rate."""
    one = [math.comb(batches, n) * rate ** n * (1.0 - rate) ** (batches - n)
           for n in range(MAX_ALARMS + 1)]
    # State (alarms, streams with an alarm), only up to MAX_ALARMS alarms.
    state = {(0, 0): 1.0}
    for _ in range(streams):
        new = {}
        for (x, k), p in state.items():
            for n in range(MAX_ALARMS + 1 - x):
                key = (x + n, k + (n > 0))
                new[key] = new.get(key, 0.0) + p * one[n]
        state = new
    rule_alarms = math.fsum(state.values())
    both = math.fsum(p for (_, k), p in state.items() if k <= MAX_STREAMS)
    none = (1.0 - rate) ** batches
    rule_streams = math.fsum(math.comb(streams, k) * (1.0 - none) ** k * none ** (streams - k)
                             for k in range(MAX_STREAMS + 1))
    return rule_alarms, rule_streams, both


def expected_pass(count, n_batches, streams=30, nodes=200):
    """Pass probabilities averaged over rate * n_batches ~ Gamma(count + 0.5)."""
    quantiles = gamma.ppf((np.arange(nodes) + 0.5) / nodes, count + 0.5)
    values = np.array([pass_probability(min(q / n_batches, 1.0), streams) for q in quantiles])
    return [round(float(v), 4) for v in values.mean(axis=0)]


def bootstrap(matrix, points, rng, target, draws=BOOTSTRAP_DRAWS):
    """Resample whole streams with replacement and choose the point again."""
    streams = matrix.shape[0]
    chosen, invalid = [], 0
    for _ in range(draws):
        picks = np.minimum((rng.random(streams) * streams).astype(int), streams - 1)
        try:
            chosen.append(select(matrix[picks].sum(axis=0), target)[0])
        except CalibrationError:
            invalid += 1
    out = {"draws": draws, "invalid": invalid, "percentiles": {}}
    if chosen:
        for q in (5, 50, 95):
            index, limits = points[int(np.percentile(chosen, q, method="lower"))]
            out["percentiles"][str(q)] = {"grid_index": index, **limits}
    return out


def calibrate(streams, model, reference, taskset_id, taskset_sha256, rng=None,
              target=TARGET_COUNT, draws=BOOTSTRAP_DRAWS):
    """(thresholds, report) from an iterable of control streams, each a list of (tasks, labels)."""
    p0 = round(reference["errors"] / reference["n_labelled"], 6)
    p1 = round(p0 + ACCURACY_RISE, 6)
    points = grid(p0, p1)
    if rng is None:
        from b19_stream import core, layout

        rng = core.rng_for(layout.ROOT_SEED, layout.FAMILY, taskset_id, "calibration-bootstrap", 0)
    matrix = {m: [] for m in constants.MONITORS}
    family = {m: 0 for m in constants.MONITORS}
    n_batches = 0
    for batches in streams:
        batches = list(batches)
        n_batches += len(batches)
        counts, tests = count_stream(batches, model, reference, points, taskset_id)
        for m in constants.MONITORS:
            matrix[m].append(counts[m])
            family[m] = family[m] + tests[m]
    matrix = {m: np.array(v) for m, v in matrix.items()}
    n_streams = len(matrix[constants.MONITORS[0]])

    thresholds = {
        "schema": constants.THRESHOLDS_SCHEMA,
        "taskset_sha256": taskset_sha256,
        "reference_summary_sha256": reference["sha256"],
        "model_sha256": reference["artefact_sha256"],
        "calibration_split": "control_a",
        "target_count": target,
        "n_batches": n_batches,
        "n_streams": n_streams,
        "label_delay_batches": constants.LABEL_DELAY,
        "monitors": {},
    }
    report = {}
    for m in constants.MONITORS:
        curve = matrix[m].sum(axis=0)
        i, selection, edge = select(curve, target)
        grid_index, limits = points[m][i]
        thresholds["monitors"][m] = {"grid_index": grid_index, **limits}
        alarms, tests = int(curve[i]), int(family[m][i])
        interval = cp_interval(alarms, n_batches)
        report[m] = {
            "alarms": alarms,
            "streams_with_alarm": int((matrix[m][:, i] > 0).sum()),
            # family of the strongest channel of each alarm batch
            "alarms_by_family": {"test": tests, "cusum": alarms - tests},
            "selection": selection,
            "edge": edge,
            "curve": [int(a) for a in curve],
            "cp_interval_95": [round(float(v), 6) for v in interval],
            "bootstrap": bootstrap(matrix[m], points[m], rng, target, draws),
            "expected_pass": dict(zip(("rule_alarms", "rule_streams", "both"),
                                      expected_pass(alarms, n_batches, n_streams))),
        }
    return thresholds, report


# --- files --------------------------------------------------------------------------------------

def _git(brief, *args):
    return subprocess.run(["git", "--no-optional-locks", "-C", str(brief), *args], check=True,
                          capture_output=True, text=True).stdout


def clean_commit(brief=BRIEF):
    """HEAD, or an error when brief-19 has an uncommitted change outside the plan files."""
    allowed = tuple(f"plan/{name}" for name in OUTPUTS + INPUTS)
    status = _git(brief, "status", "--porcelain", "--untracked-files=all", "--", ".")
    dirty = [line[3:] for line in status.splitlines() if not line.endswith(allowed)]
    if dirty:
        raise CalibrationError(f"uncommitted changes in brief-19: {', '.join(dirty[:5])}")
    return _git(brief, "rev-parse", "HEAD").strip()


def config_hashes(model_sha, reference_sha, taskset_sha, target, brief=BRIEF):
    """Monitor -> hash of everything that defines its configuration."""
    code = sorted((brief / "b19_monitor").glob("*.py")) + [brief / "b19_score" / "calibrate.py"]
    base = {
        "code": {p.name: canonical.sha256_hex(p.read_bytes().replace(b"\r\n", b"\n")) for p in code},
        "model": model_sha, "reference": reference_sha, "taskset": taskset_sha, "target": target,
    }
    grids = {"data-drift": list(DATA_J), "prediction-drift": list(DATA_J), "accuracy": list(ACCURACY_H)}
    return {m: canonical.sha256_hex(canonical.dumps(dict(base, monitor=m, grid=grids[m])))
            for m in constants.MONITORS}


def _log(path, commit, hashes, mode, status, reason=None):
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    with open(path, "ab") as handle:
        for name in constants.MONITORS:
            handle.write(canonical.dumps_line({
                "started_at": now, "git_commit": commit, "monitor": name,
                "config_sha256": hashes[name], "mode": mode, "status": status, "reason": reason}))


def configs_tried(path):
    rows = [json.loads(line) for line in Path(path).read_bytes().splitlines() if line]
    return len({(row["monitor"], row["config_sha256"]) for row in rows})


def run(model, reference, taskset_id="stream-v1", plan_dir=PLAN_DIR):
    """Calibrate on control_a and write the three plan files.

    With thresholds already present this is a check run: the bytes must be equal and only the log
    grows. The log gets a row before control_a is first read, so a crashed run stays visible.
    """
    from b19_stream import layout

    plan_dir = Path(plan_dir)
    commit = clean_commit()
    manifest = json.loads((STREAM_V1 / "manifest.json").read_bytes())
    taskset_sha = manifest["taskset_sha256"]
    if canonical.sha256_hex((STREAM_V1 / "SHA256SUMS").read_bytes()) != taskset_sha:
        raise CalibrationError("SHA256SUMS differs from the manifest")
    model_sha = canonical.sha256_hex(train_standin.model_bytes(model))
    if model_sha != reference["artefact_sha256"] or reference["taskset_sha256"] != taskset_sha:
        raise CalibrationError("model, reference summary and task set do not belong together")

    target_file = plan_dir / "thresholds-v1.json"
    mode = "check" if target_file.exists() else "calibrate"
    log = plan_dir / "calibration-log.ndjson"
    hashes = config_hashes(model_sha, reference["sha256"], taskset_sha, TARGET_COUNT)
    _log(log, commit, hashes, mode, "started")
    try:
        streams = (load("control_a", s, taskset_id) for s in range(layout.shape(taskset_id).n_streams)
                   if layout.split_of(s, taskset_id) == "control_a")
        thresholds, report = calibrate(streams, model, reference, taskset_id, taskset_sha)
        data = canonical.dumps_line(thresholds)
        if mode == "check" and target_file.read_bytes() != data:
            raise CalibrationError("the check run gives other thresholds than the committed file")
    except BaseException as error:
        _log(log, commit, hashes, mode, "failed", type(error).__name__)
        raise
    _log(log, commit, hashes, mode, "done")
    if mode == "calibrate":
        target_file.write_bytes(data)
        (plan_dir / "calibration-v1.json").write_bytes(canonical.dumps_line({
            "schema": "b19-calibration/v1",
            "thresholds_sha256": canonical.sha256_hex(data),
            "git_commit": commit,
            "configs_tried": configs_tried(log),
            "grid_points": {"data-drift": len(DATA_J), "prediction-drift": len(DATA_J),
                            "accuracy": len(ACCURACY_H)},
            "monitors": report,
        }))
    return thresholds, report
