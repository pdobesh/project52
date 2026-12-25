"""The audit chart: hand-made sequences, simulated false alarms and delays, a chart that must fail."""
import math
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from b18_audit.cusum import Cusum  # noqa: E402

RUNS = 20_000


def alarm_times(error_rate, length, seed, p0=0.10, p1=0.25, h=6.0, runs=RUNS):
    """Position of the first alarm per run, `length + 1` without one. Same recursion, vectorised."""
    rng = np.random.default_rng(seed)
    chart = Cusum(p0, p1, h)
    s, first = np.zeros(runs), np.full(runs, length + 1)
    for position in range(1, length + 1):
        wrong = rng.random(runs) < error_rate
        s = np.maximum(0.0, s + np.where(wrong, chart.step_wrong, chart.step_right))
        first[(s >= h) & (first > length)] = position
    return first


def test_steps_are_natural_logarithms():
    chart = Cusum()
    assert chart.step_wrong == pytest.approx(0.916291, abs=1e-6)
    assert chart.step_right == pytest.approx(-0.182322, abs=1e-6)


def test_seven_errors_alarm_and_six_do_not():
    chart = Cusum()
    assert [chart.update(True) for _ in range(7)] == [False] * 6 + [True]
    assert chart.alarm_at == 7 and chart.s == pytest.approx(7 * math.log(2.5))


def test_chart_is_frozen_after_the_alarm():
    chart = Cusum()
    for _ in range(7):
        chart.update(True)
    before = chart.state()
    assert chart.update(False) and chart.update(True)
    assert chart.state() == before


def test_correct_answers_never_go_below_zero():
    chart = Cusum()
    assert not any(chart.update(False) for _ in range(50))
    assert chart.s == 0.0 and chart.n == 50


def test_restore_continues_the_same_chart():
    results = [bool(x) for x in np.random.default_rng(3).random(300) < 0.2]
    whole, parts = Cusum(), Cusum()
    for wrong in results:
        whole.update(wrong)
        parts.update(wrong)
        parts = Cusum().restore(parts.state())
    assert whole.state() == parts.state()


def test_vectorised_recursion_equals_the_class():
    rng = np.random.default_rng(11)
    draws = rng.random((400, 1)) < 0.25
    chart = Cusum()
    for wrong in draws[:, 0]:
        chart.update(bool(wrong))
    assert alarm_times(0.25, 400, 11, runs=1)[0] == chart.alarm_at


@pytest.mark.parametrize(("rate", "low", "high"), [(0.10, 0.047, 0.067), (0.07, 0.0, 0.005)])
def test_false_alarms_in_500_audits(rate, low, high):
    assert low <= np.mean(alarm_times(rate, 500, 20270101) <= 500) <= high


@pytest.mark.parametrize(("rate", "expected"), [(0.25, 51), (0.30, 35)])
def test_median_delay(rate, expected):
    assert abs(np.median(alarm_times(rate, 600, 20270102)) - expected) <= 3


def test_chart_in_control_below_x_must_fail():
    share = np.mean(alarm_times(0.07, 500, 20270103, p0=0.05, p1=0.20, h=4.0) <= 500)
    assert abs(share - 0.79) <= 0.02


@pytest.mark.parametrize("args", [(0.25, 0.10, 6.0), (0.0, 0.25, 6.0), (0.10, 0.25, 0.0)])
def test_bad_constants_are_refused(args):
    with pytest.raises(ValueError):
        Cusum(*args)


def test_only_a_bool_counts():
    with pytest.raises(TypeError):
        Cusum().update(1)
