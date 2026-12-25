"""Rows of one batch and of one stream.

The base draws of a batch depend only on its global index, never on a drift type: an injection is an edit
of that base, so the rows before the onset are the same with and without it. No BLAS is used and sums
have a fixed order, so that the bytes do not depend on threads or instruction sets.
"""

import json
from datetime import datetime, timedelta

import numpy as np

from b19_stream import core, dgp, layout

_PROTOTYPES = np.array(dgp.PROTOTYPES + (dgp.UNSEEN_PROTOTYPE,))
_UNSEEN = 6
_NAMES = dgp.CLASSES + (dgp.UNSEEN,)
_START = datetime.strptime(dgp.START, "%Y-%m-%dT%H:%M:%SZ")


def _cumulative(probabilities):
    result = np.round(np.cumsum(probabilities), 6)
    result[-1] = 1.0
    return result


def _rounded(values, decimals=6):
    return np.round(values, decimals) + 0.0  # + 0.0 turns -0.0 into 0.0


def signal_summary(service, x, minutes):
    """Text made from the signals of the line, never from the label."""
    named = [i for i in sorted(range(10), key=lambda i: (-abs(x[i]), i))
             if abs(x[i]) >= dgp.SUMMARY_THRESHOLD][:dgp.SUMMARY_SIGNALS]
    above = [dgp.SIGNAL_WORDS[i] for i in named if x[i] > 0]
    below = [dgp.SIGNAL_WORDS[i] for i in named if x[i] < 0]
    parts = [f"{' and '.join(words)} {side} baseline"
             for words, side in ((above, "above"), (below, "below")) if words]
    return f"{service}: {', '.join(parts) or 'signals close to baseline'} for {minutes} minutes"


def posterior(x, noise_sd=dgp.NOISE_SD, priors=dgp.PRIORS, unseen_share=0.0, dropped=None):
    """P(label_observed = c | x) per row: six classes, plus `unseen` when unseen_share > 0.

    `priors` are those of the six classes among the tasks that are not unseen. `dropped` is the index
    of a feature that carries no information (a broken one).
    """
    x = np.asarray(x, dtype=float)
    keep = [j for j in range(10) if j != dropped]
    n = dgp.DIFFICULTY_GRID
    d = (np.arange(n) + 0.5) / n
    density = 6 * d * (1 - d)
    weights = np.append(d * dgp.MAX_CONFUSER_WEIGHT, dgp.MAX_CONFUSER_WEIGHT)
    masses = np.append((1 - dgp.AMBIGUOUS_P) * density / np.cumsum(density)[-1], dgp.AMBIGUOUS_P)

    n_proto = 7 if unseen_share else 6
    nearest = None
    for c in range(n_proto):
        square = 0.0
        for j in keep:
            square = square + (x[:, j] - _PROTOTYPES[c, j]) ** 2
        nearest = square if nearest is None else np.minimum(nearest, square)

    def density_of(c, k):
        offset2 = dot = 0.0
        step2 = 0.0
        for j in keep:
            offset = x[:, j] - _PROTOTYPES[c, j]
            step = _PROTOTYPES[k, j] - _PROTOTYPES[c, j]
            offset2 = offset2 + offset ** 2
            dot = dot + offset * step
            step2 += step ** 2
        square = (offset2 - nearest)[:, None] - 2 * weights[None] * dot[:, None] + weights[None] ** 2 * step2
        likelihood = np.exp(-square / (2 * noise_sd ** 2))
        return np.cumsum(likelihood * masses[None], axis=1)[:, -1]

    joint = np.zeros((len(x), n_proto))
    for c in range(6):
        for k, q in enumerate(dgp.CONFUSERS[c]):
            if q:
                joint[:, c] = joint[:, c] + (1 - unseen_share) * priors[c] * q * density_of(c, k)
    if unseen_share:
        for k in range(6):
            joint[:, _UNSEEN] = joint[:, _UNSEEN] + unseen_share / 6 * density_of(_UNSEEN, k)
    total = 0.0
    for c in range(n_proto):
        total = total + joint[:, c]
    true = joint / total[:, None]
    known = 0.0
    for c in range(6):
        known = known + true[:, c]
    e = dgp.LABEL_NOISE_P
    observed = true.copy()
    observed[:, :6] = (1 - e) * true[:, :6] + e * (known[:, None] - true[:, :6]) / 5
    return observed


def make_batch(taskset_id, big_b, day, split, kind=None, d=-1, channel=None, noise_sd=dgp.NOISE_SD):
    """Rows of global batch `big_b` dated `day` days after the start. d = batch minus onset.

    The injection `kind` applies when d >= 0; `channel` names the x_ feature it moves.
    """
    size = layout.BATCH_SIZE

    def rng(purpose):
        return core.rng_for(layout.ROOT_SEED, layout.FAMILY, taskset_id, purpose, big_b)

    truth = rng("truth").random((size, 6))
    z = rng("signal").standard_normal((size, 10))
    f = _rounded(rng("fingerprint").standard_normal((size, 6)))
    context = rng("context").random((size, 2))
    noise = rng("label").random((size, 2))
    active = kind if kind is not None and d >= 0 else None

    priors = dgp.CLASS_MIX_PRIORS if active == "class_mix" else dgp.PRIORS
    true = np.searchsorted(_cumulative(priors), truth[:, 0], side="right")
    confuser = np.empty(size, dtype=np.int64)
    for c in range(6):
        rows = true == c
        confuser[rows] = np.searchsorted(_cumulative(dgp.CONFUSERS[c]), truth[rows, 1], side="right")
    difficulty = _rounded(np.median(truth[:, 2:5], axis=1))
    ambiguous = truth[:, 5] < dgp.AMBIGUOUS_P

    hit = np.zeros(size, dtype=bool)
    if active in ("broken_feature", "unseen_class"):
        inject = rng("inject_rows").random((size, 2))
        count = dgp.BROKEN_ROWS if active == "broken_feature" else dgp.UNSEEN_ROWS
        hit[np.argsort(inject[:, 0], kind="stable")[:count]] = True
        if active == "unseen_class":
            true[hit] = _UNSEEN
            confuser[hit] = np.minimum((inject[hit, 1] * 6).astype(np.int64), 5)

    weight = np.where(ambiguous, dgp.MAX_CONFUSER_WEIGHT, dgp.MAX_CONFUSER_WEIGHT * difficulty)[:, None]
    x = _rounded((1 - weight) * _PROTOTYPES[true] + weight * _PROTOTYPES[confuser] + noise_sd * z)

    options = {"noise_sd": noise_sd, "priors": priors}
    if active == "unseen_class":
        options["unseen_share"] = dgp.UNSEEN_ROWS / size
    best = posterior(x, **options).max(axis=1)  # before any shift of x
    column = None if channel is None else dgp.SIGNALS.index(channel)
    if active in ("covariate_shift", "gradual_ramp"):
        sd = dgp.feature_sd(noise_sd)[column]
        step = 0.5 if active == "covariate_shift" else 0.05 * (d + 1)
        x[:, column] = _rounded(x[:, column] + step * sd)
    elif active == "broken_feature":
        x[hit, column] = 0.0
        best[hit] = posterior(x[hit], dropped=column, **options).max(axis=1)
    best = _rounded(best, 4)

    observed = true.copy()
    for i in np.flatnonzero((noise[:, 0] < dgp.LABEL_NOISE_P) & (true != _UNSEEN)):
        others = [c for c in range(6) if c != true[i]]
        observed[i] = others[min(int(noise[i, 1] * 5), 4)]

    names = list(_NAMES)
    if active == "concept_swap":
        a, b = (dgp.CLASSES.index(c) for c in dgp.SWAPPED)
        names[a], names[b] = names[b], names[a]

    start = _START + timedelta(days=day)
    tasks, labels = [], []
    rows = zip(x.tolist(), f.tolist(), context.tolist(), true.tolist(), confuser.tolist(),
               observed.tolist(), difficulty.tolist(), ambiguous.tolist(), best.tolist())
    for i, (xi, fi, ctx, t, k, o, diff, amb, p) in enumerate(rows):
        n = size * big_b + i
        service = dgp.SERVICES[min(int(ctx[0] * 8), 7)]
        minutes = 3 + min(int(ctx[1] * 58), 57)
        task_id = core.task_id(taskset_id, n)
        task = {
            "task_id": task_id, "group_id": core.group_id(taskset_id, n), "variant_no": 1, "split": split,
            "service": service,
            "ts": (start + timedelta(seconds=i * dgp.ROW_STEP_SECONDS)).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "summary": signal_summary(service, xi, minutes),
        }
        task.update(zip(dgp.SIGNALS, xi))
        task.update(zip(dgp.FINGERPRINTS, fi))
        tasks.append(task)
        labels.append({"task_id": task_id, "fault_class": names[t], "difficulty": diff,
                       "confuser_class": names[k], "ambiguous": amb, "label_observed": names[o],
                       "bayes_p": p})
    return tasks, labels


def generate_batch(taskset_id, s, b, noise_sd=dgp.NOISE_SD):
    """(tasks, labels) of batch b of stream s; s=None gives reference batch b."""
    big_b = layout.batch_index(taskset_id, s, b)
    if s is None:
        return make_batch(taskset_id, big_b, b - dgp.REFERENCE_DAYS_BEFORE, "reference", noise_sd=noise_sd)
    row = layout.injection(taskset_id, s)
    extra = {}
    if row is not None:
        extra = {"kind": row["type"], "d": b - row["onset_batch"], "channel": row["channel"]}
    return make_batch(taskset_id, big_b, b, layout.split_of(s, taskset_id), noise_sd=noise_sd, **extra)


def generate_stream(taskset_id, s):
    """The batches of stream s, as (tasks, labels) pairs."""
    for b in range(layout.shape(taskset_id).stream_batches):
        yield generate_batch(taskset_id, s, b)


def generate_reference(taskset_id):
    tasks, labels = [], []
    for b in range(layout.shape(taskset_id).reference_batches):
        more_tasks, more_labels = generate_batch(taskset_id, None, b)
        tasks += more_tasks
        labels += more_labels
    return tasks, labels


# Fast writer: the same bytes as core.dumps_line, one format string per row.

_X = dict.fromkeys(dgp.SIGNALS + dgp.FINGERPRINTS, "%.6f")
_TASK_KEYS = sorted(("task_id", "group_id", "variant_no", "split", "service", "ts", "summary",
                     *dgp.SIGNALS, *dgp.FINGERPRINTS))
_TASK_FORMAT = "{" + ",".join(
    f'"{k}":' + _X.get(k, "%d" if k == "variant_no" else "%s") for k in _TASK_KEYS) + "}\n"
_LABEL_FORMAT = ('{"ambiguous":%s,"bayes_p":%.6f,"confuser_class":"%s","difficulty":%.6f,'
                 '"fault_class":"%s","label_observed":"%s","task_id":"%s"}\n')
_STRINGS = ("task_id", "group_id", "split", "service", "ts", "summary")


def _no_negative_zero(line):
    if "-0.000000" in line:
        line = line.replace(":-0.000000,", ":0.000000,").replace(":-0.000000}", ":0.000000}")
    return line


def task_bytes(tasks):
    lines = []
    for row in tasks:
        values = tuple(json.dumps(row[k], ensure_ascii=False) if k in _STRINGS else row[k]
                       for k in _TASK_KEYS)
        lines.append(_no_negative_zero(_TASK_FORMAT % values))
    return "".join(lines).encode("utf-8")


def label_bytes(labels):
    return "".join(
        _no_negative_zero(_LABEL_FORMAT % (
            "true" if r["ambiguous"] else "false", r["bayes_p"], r["confuser_class"], r["difficulty"],
            r["fault_class"], r["label_observed"], r["task_id"]))
        for r in labels).encode("utf-8")
