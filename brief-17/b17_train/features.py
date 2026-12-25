"""Model inputs: x_01..x_10, f_01..f_06, then `service` one-hot over the values seen in train.

The exported graph follows b17_serve/model.py: input `features` (float32 [N, 16],
order of NUMERIC) and input `service` (string [N, 1]). The one-hot encoding is
inside the graph; an unknown service gives all zeros.
"""
NUMERIC = tuple([f"x_{i:02d}" for i in range(1, 11)] + [f"f_{i:02d}" for i in range(1, 7)])
INPUT_NAME = "features"
SERVICE_INPUT = "service"


def services_of(rows) -> list:
    return sorted({row["service"] for row in rows})


def matrix(rows, services) -> list:
    """Rows of floats in model column order; numpy converts them to float32."""
    return [[float(row[name]) for name in NUMERIC]
            + [1.0 if row["service"] == name else 0.0 for name in services]
            for row in rows]
