"""ONNX model of the package. numpy and onnxruntime are imported only when a model is loaded.

Graph contract: the inputs are either one per feature, named as the task field (float32 [N, 1], `service`
string [N, 1]), or one float32 [N, 16] input in the order of NUMERIC plus an optional `service` string input.
The probabilities are the output of shape [N, 6] in the order of CLASSES (no ZipMap).
"""
from b17_rules.classes import CLASSES

NUMERIC = tuple(f"x_{i:02d}" for i in range(1, 11)) + tuple(f"f_{i:02d}" for i in range(1, 7))


def load(model_bytes: bytes):
    """Return predict(task) -> list of class probabilities."""
    import numpy
    import onnxruntime

    session = onnxruntime.InferenceSession(model_bytes, providers=["CPUExecutionProvider"])
    names = [item.name for item in session.get_inputs()]
    matrix = [name for name in names if name != "service" and name not in NUMERIC]
    if len(matrix) > 1 or (matrix and any(name in NUMERIC for name in names)):
        raise ValueError(f"unknown model inputs: {names}")

    def predict(task: dict) -> list:
        feed = {}
        for name in names:
            if name == "service":
                feed[name] = numpy.array([[task["service"]]], dtype=object)
            elif name in NUMERIC:
                feed[name] = numpy.array([[task[name]]], dtype=numpy.float32)
            else:
                feed[name] = numpy.array([[task[key] for key in NUMERIC]], dtype=numpy.float32)
        for output in session.run(None, feed):
            shape = getattr(output, "shape", None)
            if shape is not None and tuple(shape) == (1, len(CLASSES)):
                return [float(value) for value in output[0]]
        raise ValueError("the model has no probability output of shape [N, 6]")

    return predict
