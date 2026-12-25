"""The six injections, on the test set `stream-selftest` (never on the drift split of stream-v1)."""

import numpy as np
import pytest

from b19_stream import core, dgp, generate, layout

SELFTEST = "stream-selftest"


def first_stream(kind):
    row = next(r for r in layout.injections(SELFTEST) if r["type"] == kind)
    return row["stream_index"], row


def base(s, b):
    """The same batch without any injection."""
    return generate.make_batch(SELFTEST, layout.batch_index(SELFTEST, s, b), b, "drift")


def x_of(tasks):
    return np.array([[t[k] for k in dgp.SIGNALS] for t in tasks])


def changed_fields(one, other):
    return {k for a, b in zip(one, other) for k in a if a[k] != b[k]}


@pytest.mark.parametrize("kind", dgp.DRIFT_TYPES)
def test_rows_before_the_onset_are_the_base_rows(kind):
    s, row = first_stream(kind)
    before = generate.generate_batch(SELFTEST, s, row["onset_batch"] - 1)
    plain = base(s, row["onset_batch"] - 1)
    assert core.ndjson_bytes(before[0]) == core.ndjson_bytes(plain[0])
    assert core.ndjson_bytes(before[1]) == core.ndjson_bytes(plain[1])
    # An injection one batch early would be noticed: the batch of the onset does differ.
    at = generate.generate_batch(SELFTEST, s, row["onset_batch"])
    plain = base(s, row["onset_batch"])
    assert core.ndjson_bytes(at[0] + at[1]) != core.ndjson_bytes(plain[0] + plain[1])


@pytest.mark.parametrize("kind,d,step", [("covariate_shift", 0, 0.5), ("covariate_shift", 14, 0.5),
                                         ("gradual_ramp", 0, 0.05), ("gradual_ramp", 14, 0.75)])
def test_shifts(kind, d, step):
    s, row = first_stream(kind)
    column = dgp.SIGNALS.index(row["channel"])
    b = row["onset_batch"] + d
    (tasks, labels), (plain, plain_labels) = generate.generate_batch(SELFTEST, s, b), base(s, b)
    moved = x_of(tasks) - x_of(plain)
    assert np.allclose(moved[:, column], step * dgp.feature_sd()[column], atol=2e-6)
    assert not np.delete(moved, column, axis=1).any()
    assert changed_fields(tasks, plain) <= {row["channel"], "summary"}
    assert labels == plain_labels


def test_broken_feature():
    s, row = first_stream("broken_feature")
    b = row["onset_batch"] + 3
    (tasks, labels), (plain, plain_labels) = generate.generate_batch(SELFTEST, s, b), base(s, b)
    zero = [t[row["channel"]] == 0.0 for t in tasks]
    assert sum(zero) == 60
    assert changed_fields(tasks, plain) <= {row["channel"], "summary"}
    assert changed_fields(labels, plain_labels) == {"bayes_p"}
    assert all(a == c for a, c, hit in zip(labels, plain_labels, zero) if not hit)
    other = [t[row["channel"]] == 0.0 for t in generate.generate_batch(SELFTEST, s, b + 1)[0]]
    assert sum(other) == 60 and other != zero


def test_class_mix():
    s, row = first_stream("class_mix")
    b = row["onset_batch"]
    share = plain_share = 0
    for i in range(5):
        labels = generate.generate_batch(SELFTEST, s, b + i)[1]
        share += sum(r["fault_class"] == "cpu_saturation" for r in labels)
        plain_share += sum(r["fault_class"] == "cpu_saturation" for r in base(s, b + i)[1])
    assert 440 < share < 560 and 250 < plain_share < 350


def test_concept_swap():
    s, row = first_stream("concept_swap")
    b = row["onset_batch"] + 1
    (tasks, labels), (plain, plain_labels) = generate.generate_batch(SELFTEST, s, b), base(s, b)
    assert core.ndjson_bytes(tasks) == core.ndjson_bytes(plain)
    swap = dict(zip(dgp.SWAPPED, dgp.SWAPPED[::-1]))
    for field in ("fault_class", "confuser_class", "label_observed"):
        assert [r[field] for r in labels] == [swap.get(r[field], r[field]) for r in plain_labels]
        assert [r[field] for r in labels] != [r[field] for r in plain_labels]
    assert changed_fields(labels, plain_labels) == {"fault_class", "confuser_class", "label_observed"}


def test_unseen_class():
    s, row = first_stream("unseen_class")
    b = row["onset_batch"]
    (tasks, labels), (_, plain_labels) = generate.generate_batch(SELFTEST, s, b), base(s, b)
    unseen = [r for r in labels if r["fault_class"] == "unseen"]
    assert len(unseen) == 40 and all(r["label_observed"] == "unseen" for r in unseen)
    assert all(r["confuser_class"] in dgp.CLASSES for r in unseen)
    keep = ("task_id", "difficulty", "ambiguous")
    assert [[r[k] for k in keep] for r in labels] == [[r[k] for k in keep] for r in plain_labels]
    x = x_of(tasks)[[r["fault_class"] == "unseen" for r in labels]]
    assert x[:, 9].mean() < -2 and x[:, 0].mean() < -0.8


def test_posterior_rows_add_up_to_one():
    x = x_of(generate.generate_batch(SELFTEST, None, 0)[0])
    for options in ({}, {"unseen_share": 0.2}, {"dropped": 3}, {"priors": dgp.CLASS_MIX_PRIORS}):
        assert np.allclose(generate.posterior(x, **options).sum(axis=1), 1)
