"""Bernoulli CUSUM over audited decisions. Standard library only: it runs in `rl-ds-audit`."""

import math


class Cusum:
    """One-sided chart: S = max(0, S + ln LR), alarm at S >= h. Natural logarithm.

    `p0` is the error rate in control, `p1` the rate the chart is tuned to. After the first alarm the
    chart is frozen: later results change nothing and `update` keeps returning True.
    """

    def __init__(self, p0=0.10, p1=0.25, h=6.0):
        if not 0.0 < p0 < p1 < 1.0:
            raise ValueError("the chart needs 0 < p0 < p1 < 1")
        if not h > 0.0:
            raise ValueError("the limit must be positive")
        self.p0, self.p1, self.h = p0, p1, h
        self.step_wrong = math.log(p1 / p0)
        self.step_right = math.log((1.0 - p1) / (1.0 - p0))
        self.reset()

    def reset(self):
        self.s = 0.0
        self.n = 0
        self.wrong = 0
        self.alarm_at = None

    def update(self, wrong):
        """Add one audited decision. True once the chart is in alarm."""
        if not isinstance(wrong, bool):
            raise TypeError("wrong must be a bool")
        if self.alarm_at is None:
            self.n += 1
            self.wrong += wrong
            self.s = max(0.0, self.s + (self.step_wrong if wrong else self.step_right))
            if self.s >= self.h:
                self.alarm_at = self.n
        return self.alarm_at is not None

    def state(self):
        """The four values that continue the chart in another process."""
        return {"s": self.s, "n": self.n, "wrong": self.wrong, "alarm_at": self.alarm_at}

    def restore(self, state):
        self.s, self.n = float(state["s"]), int(state["n"])
        self.wrong, self.alarm_at = int(state["wrong"]), state["alarm_at"]
        return self
