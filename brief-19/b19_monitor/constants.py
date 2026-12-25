"""Shared constants of the monitor. Other modules read them from here."""

# Order of the class table in ds-interfaces-v1.md, section 4. Fixed here, never read from the set.
CLASSES = (
    "cpu_saturation",
    "memory_leak",
    "crash_loop",
    "error_burst",
    "latency_regression",
    "queue_lag",
)

FEATURES = tuple(f"x_{i:02d}" for i in range(1, 11))
FINGERPRINTS = tuple(f"f_{i:02d}" for i in range(1, 7))

BATCH_SIZE = 200
LABEL_DELAY = 3
N_BATCHES = 60

MONITORS = ("data-drift", "prediction-drift", "accuracy")
BASELINES = ("static-limit", "psi")
ZERO_CHANNEL = "zero_or_missing"

# Data-drift channels in the order that also breaks ties.
DATA_CHANNELS = FEATURES + ("service", ZERO_CHANNEL)
PREDICTION_CHANNELS = ("pred_mix", "p_max")
ACCURACY_CHANNELS = ("error_rate",)

# A channel with fewer valid values, and a batch with fewer rows, is not tested.
MIN_VALUES = 50

MODEL_ID = "b19-standin"
EXECUTED_VERSION = "1"
SOURCE = "drill"

MODEL_SCHEMA = "b19-standin/v1"
REFERENCE_SCHEMA = "b19-reference-summary/v1"
THRESHOLDS_SCHEMA = "b19-thresholds/v1"
STATE_SCHEMA = "b19-monitor-state/v1"
ALARM_SCHEMA = "b19-alarm/v1"
