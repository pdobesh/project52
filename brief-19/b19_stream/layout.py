"""Stream and batch indices and the injection manifest. No rows are built here.

`stream-v1` (and any test set other than the stub) has 180 streams of 60 batches: control_a 0-29,
control_b 30-59, drift 60 + 20*t + k for type t and k in 0..19. The stub has two streams of 12 batches.
"""

import hashlib
from dataclasses import dataclass

from b19_stream import core, dgp

ROOT_SEED = 20270101
FAMILY = "stream"
TASKSET_ID = "stream-v1"
STUB_TASKSET_ID = "stream-stub-v1"
BATCH_SIZE = 200
STREAMS_PER_TYPE = 20
FIRST_DRIFT_STREAM = 60
# (type, channel) of the two stub streams; both start in batch 5.
STUB_STREAMS = (("covariate_shift", "x_03"), ("concept_swap", None))
STUB_ONSET = 5


@dataclass(frozen=True)
class Shape:
    reference_batches: int
    stream_batches: int
    n_streams: int


FULL_SHAPE = Shape(100, 60, 180)
STUB_SHAPE = Shape(10, 12, len(STUB_STREAMS))


def shape(taskset_id=TASKSET_ID):
    return STUB_SHAPE if taskset_id == STUB_TASKSET_ID else FULL_SHAPE


def _check_stream(taskset_id, s):
    if not 0 <= s < shape(taskset_id).n_streams:
        raise ValueError(f"no stream {s} in {taskset_id}")


def stream_id(taskset_id, s):
    return hashlib.sha256(f"{taskset_id}/stream/{s}".encode()).hexdigest()[:16]


def split_of(s, taskset_id=TASKSET_ID):
    _check_stream(taskset_id, s)
    if taskset_id == STUB_TASKSET_ID:
        return "demo"
    if s < 30:
        return "control_a"
    return "control_b" if s < FIRST_DRIFT_STREAM else "drift"


def drift_type_of(s, taskset_id=TASKSET_ID):
    _check_stream(taskset_id, s)
    if taskset_id == STUB_TASKSET_ID:
        return STUB_STREAMS[s][0]
    if s < FIRST_DRIFT_STREAM:
        return None
    return dgp.DRIFT_TYPES[(s - FIRST_DRIFT_STREAM) // STREAMS_PER_TYPE]


def batch_index(taskset_id, s, b):
    """Global batch index B. s is None for the reference."""
    form = shape(taskset_id)
    if s is None:
        if not 0 <= b < form.reference_batches:
            raise ValueError(f"no reference batch {b}")
        return b
    _check_stream(taskset_id, s)
    if not 0 <= b < form.stream_batches:
        raise ValueError(f"no batch {b}")
    return form.reference_batches + form.stream_batches * s + b


def injection(taskset_id, s):
    """Manifest row of the injection of stream s, or None for a control stream."""
    kind = drift_type_of(s, taskset_id)
    if kind is None:
        return None
    channel = None
    if taskset_id == STUB_TASKSET_ID:
        onset, channel = STUB_ONSET, STUB_STREAMS[s][1]
    else:
        u = core.rng_for(ROOT_SEED, FAMILY, taskset_id, "onset", s).random(1)
        onset = 11 + min(int(u[0] * 30), 29)
        if kind in dgp.CHANNEL_TYPES:
            type_no, k = divmod(s - FIRST_DRIFT_STREAM, STREAMS_PER_TYPE)
            u = core.rng_for(ROOT_SEED, FAMILY, taskset_id, "channel", type_no).random(STREAMS_PER_TYPE)
            order = u.argsort(kind="stable")
            channel = dgp.SIGNALS[int(order[k]) % 10]
    size, unit = dgp.SIZES[kind]
    expected = [] if channel is None else [channel]
    if kind == "broken_feature":
        expected.append("zero_or_missing")
    classes = {"concept_swap": list(dgp.SWAPPED), "class_mix": [dgp.CLASSES[0]]}.get(kind, [])
    return {"stream_id": stream_id(taskset_id, s), "stream_index": s, "type": kind, "onset_batch": onset,
            "size": size, "size_unit": unit, "channel": channel, "expected_channels": expected,
            "classes": classes}


def injections(taskset_id):
    rows = (injection(taskset_id, s) for s in range(shape(taskset_id).n_streams))
    return [row for row in rows if row is not None]


def injections_bytes(taskset_id):
    return core.ndjson_bytes(injections(taskset_id))


def splits(taskset_id):
    """Split name -> number of rows."""
    form = shape(taskset_id)
    result = {"reference": form.reference_batches * BATCH_SIZE}
    for s in range(form.n_streams):
        name = split_of(s, taskset_id)
        result[name] = result.get(name, 0) + form.stream_batches * BATCH_SIZE
    return result


def description(taskset_id):
    form = shape(taskset_id)
    return {"batch_size": BATCH_SIZE, "reference_batches": form.reference_batches,
            "stream_batches": form.stream_batches, "n_streams": form.n_streams, "splits": splits(taskset_id)}
