"""A fixed rule set for triage: the baseline without a model.

Written from the field dictionary only, before any task set was generated, and never tuned on labels.
"""

NAME = "labsim-triage-rules-v1"

HIGH = 2.0     # clearly above the baseline of the service
RAISED = 1.0   # a supporting signal

# One main signal per class, for the case that no rule fires.
MAIN_SIGNAL = (
    ("x_01", "cpu_saturation"),
    ("x_02", "memory_leak"),
    ("x_03", "crash_loop"),
    ("x_04", "error_burst"),
    ("x_05", "latency_regression"),
    ("x_06", "queue_lag"),
)


def predict(task):
    if task["x_03"] >= HIGH:
        return "crash_loop"
    if task["x_07"] >= HIGH and task["x_02"] >= RAISED:
        return "memory_leak"
    if task["x_01"] >= HIGH and task["x_08"] >= RAISED:
        return "cpu_saturation"
    if task["x_06"] >= HIGH:
        return "queue_lag"
    if task["x_04"] >= HIGH and task["x_09"] >= RAISED:
        return "error_burst"
    if task["x_05"] >= HIGH:
        return "latency_regression"
    return max(MAIN_SIGNAL, key=lambda pair: task[pair[0]])[1]
