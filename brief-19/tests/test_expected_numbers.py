"""Step 6: the numbers the brief tells to expect, computed exactly and simulated.

The exact computation checks the number; the simulation calls the functions of the monitor
and checks our code. Both are needed. Seeds are fixed and never changed after a failure.
"""

import math

import numpy as np
import pytest
from scipy.stats import binom, norm

from b19_monitor import detectors
from b19_stream import core

K = 0.5
P0, P1, ROWS = 0.20, 0.30, 200


def rng(purpose, index=0):
    return core.rng_for(20270101, "stream", "b19-tests", purpose, index)


def arl(h, shift=0.0, k=K, nodes=60):
    """One-sided average run length from zero: integral equation on Gauss-Legendre nodes."""
    x, w = np.polynomial.legendre.leggauss(nodes)
    y, w = (x + 1) * h / 2, w * h / 2
    starts = np.concatenate([[0.0], y])
    system = np.eye(nodes + 1)
    system[:, 0] -= norm.cdf(k - starts - shift)
    system[:, 1:] -= w * norm.pdf(y[None, :] - starts[:, None] + k - shift)
    return float(np.linalg.solve(system, np.ones(nodes + 1))[0])


def run_lengths(purpose, runs, h, shift=0.0):
    """Mean one-sided (upper) and two-sided run length over simulated charts."""
    source = rng(purpose)
    one, two = [], []
    for _ in range(runs):
        upper = lower = 0.0
        step, first = 0, None
        while upper <= h:
            for z in (source.standard_normal(64) + shift).tolist():
                step += 1
                upper, lower = detectors.cusum_step(upper, lower, z, K)
                if first is None and max(upper, lower) > h:
                    first = step
                if upper > h:
                    break
        one.append(step)
        two.append(first)
    return float(np.mean(one)), float(np.mean(two))


def accuracy_exact(p, batches, h, p0=P0, p1=P1, rows=ROWS):
    """Probability of an alarm within the given labelled batches, starting from zero.

    A state is (batches, errors) since the sum was last zero.
    """
    a, b = detectors.bernoulli_weights(p0, p1)
    errors = np.arange(rows + 1)
    mass = binom.pmf(errors, rows, p)
    keep = mass > 1e-14
    errors, mass = errors[keep].tolist(), mass[keep].tolist()
    states, alarmed = {(0, 0): 1.0}, 0.0
    for _ in range(batches):
        new = {}
        for (count, total), weight in states.items():
            for e, q in zip(errors, mass):
                n, t = count + 1, total + e
                s = t * a + (n * rows - t) * b
                if s > h:
                    alarmed += weight * q
                    continue
                key = (0, 0) if s <= 0 else (n, t)
                new[key] = new.get(key, 0.0) + weight * q
        states = new
    return alarmed


def accuracy_simulated(purpose, p, batches, h, streams=10_000):
    errors = rng(purpose).binomial(ROWS, p, size=(streams, batches)).tolist()
    hits = 0
    for series in errors:
        s = 0.0
        for e in series:
            s = detectors.bernoulli_cusum_step(s, e, ROWS, P0, P1)
            if s > h:
                hits += 1
                break
    return hits / streams


def show(claim, stated, exact, simulated, n):
    print(f"{claim}: stated {stated}, exact {exact:.4g}, simulated {simulated:.4g} of {n}")


@pytest.mark.parametrize(
    "shift, stated, centre, tolerance",
    [(0.5, 0.99, 0.991, 0.01), (0.3, 0.44, 0.451, 0.03), (0.2, 0.10, 0.089, 0.02)],
)
def test_ks_power(shift, stated, centre, tolerance):
    low, high = 0.0, 1.0
    for _ in range(40):
        middle = (low + high) / 2
        if detectors.ks_p_value(middle, 200, 20000) < 0.00025:
            high = middle
        else:
            low = middle
    critical = high
    source = rng("ks-power", int(shift * 10))
    hits = 0
    for _ in range(60):
        reference = np.sort(source.standard_normal(20000))
        for batch in source.standard_normal((200, 200)) + shift:
            hits += detectors.ks_statistic(reference, batch) >= critical
    power = hits / 12000
    print(f"KS power at shift {shift}: stated {stated}, simulated {hits} of 12000")
    assert power == pytest.approx(centre, abs=tolerance)


@pytest.mark.parametrize(
    "h, one_sided, two_sided, tolerances, purpose",
    [(4.0, 335, 168, (30, 15), "arl-4"), (5.0, 931, 465, (85, 42), "arl-5")],
)
def test_cusum_false_alarm_runs(h, one_sided, two_sided, tolerances, purpose):
    exact = arl(h)
    assert round(exact) == one_sided and round(exact / 2) == two_sided
    one, two = run_lengths(purpose, 2000, h)
    show(f"ARL h={h} one-sided", one_sided, exact, one, "2000 runs")
    show(f"ARL h={h} two-sided", two_sided, exact / 2, two, "2000 runs")
    assert one == pytest.approx(exact, abs=tolerances[0])
    assert two == pytest.approx(exact / 2, abs=tolerances[1])
    # Must fail: the one-sided length passed off as two-sided, and k = 0.
    assert abs(one - exact / 2) > tolerances[1]
    assert abs(arl(h, k=0.0) - one_sided) > tolerances[0]


@pytest.mark.parametrize(
    "h, shift, stated, tolerance, purpose",
    [
        (4.0, 1.0, 8.4, 0.2, "delay-4"),
        (5.0, 1.0, 10.4, 0.2, "delay-5"),
        (5.5, 0.25 * math.sqrt(200), 2.4, 0.05, "delay-55"),
    ],
)
def test_cusum_delay(h, shift, stated, tolerance, purpose):
    if h == 5.5:
        assert round(shift, 1) == 3.5
    exact = arl(h, shift=shift)
    assert round(exact, 1) == stated
    delay, _ = run_lengths(purpose, 20_000, h, shift)
    show(f"delay h={h}", stated, exact, delay, "20000 runs")
    assert delay == pytest.approx(exact, abs=tolerance)


@pytest.mark.parametrize(
    "purpose, p, batches, stated, exact_value, tolerance",
    [
        ("acc-0", 0.20, 57, 0.02, 0.021, 0.006),
        ("acc-30", 0.30, 3, 0.98, 0.976, 0.007),
        ("acc-25", 0.25, 5, 0.46, 0.465, 0.02),
        ("acc-2", 0.30, 2, 0.87, 0.867, 0.014),
    ],
)
def test_accuracy_chart(purpose, p, batches, stated, exact_value, tolerance):
    exact = accuracy_exact(p, batches, 6.0)
    assert exact == pytest.approx(exact_value, abs=0.0006)
    assert abs(exact - stated) < 0.006
    simulated = accuracy_simulated(purpose, p, batches, 6.0)
    show(f"accuracy h=6 p={p} within {batches}", stated, exact, simulated, "10000 streams")
    assert simulated == pytest.approx(exact_value, abs=tolerance)


def test_accuracy_after_a_large_rise_is_almost_sure():
    assert accuracy_exact(0.36, 2, 6.0) > 0.999
    assert accuracy_exact(0.20, 60, 6.0) == pytest.approx(0.022, abs=0.0006)


def test_looking_after_each_row_gives_another_number():
    """Must fail: the chart evaluated after each label instead of at the end of a batch."""
    a, b = detectors.bernoulli_weights(P0, P1)
    source = rng("acc-rows")
    streams, hits = 1000, 0
    for _ in range(streams):
        steps = np.where(source.random(57 * ROWS) < P0, a, b)
        s = 0.0
        for step in steps.tolist():
            s = max(0.0, s + step)
            if s > 6.0:
                hits += 1
                break
    assert abs(hits / streams - 0.021) > 0.006
