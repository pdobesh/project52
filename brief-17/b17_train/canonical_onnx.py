"""canonical_sha256: numeric parameters of the ONNX graph to 6 significant digits.

Nodes in graph order, attributes sorted by name, initializers in the order of the
node inputs that use them. Names, strings and metadata are left out.
"""
import hashlib

# onnx.AttributeProto.AttributeType values
_FLOAT, _INT, _TENSOR, _FLOATS, _INTS, _TENSORS = 1, 2, 4, 6, 7, 9


def _number(value) -> str:
    value = float(value)
    return "0" if value == 0 else format(value, ".6g")


def _flat(array) -> str:
    shape = "x".join(str(size) for size in array.shape)
    return shape + ":" + ",".join(_number(v) for v in array.reshape(-1).tolist())


def canonical_sha256(model, to_array=None) -> str:
    """`to_array` turns a TensorProto into an array; default onnx.numpy_helper.to_array."""
    if to_array is None:
        from onnx import numpy_helper
        to_array = numpy_helper.to_array
    initializers = {tensor.name: tensor for tensor in model.graph.initializer}
    lines = []
    for node in model.graph.node:
        lines.append(f"node {node.domain}/{node.op_type}")
        for attr in sorted(node.attribute, key=lambda a: a.name):
            if attr.type == _FLOAT:
                value = _number(attr.f)
            elif attr.type == _INT:
                value = _number(attr.i)
            elif attr.type == _FLOATS:
                value = ",".join(_number(v) for v in attr.floats)
            elif attr.type == _INTS:
                value = ",".join(_number(v) for v in attr.ints)
            elif attr.type == _TENSOR:
                value = _flat(to_array(attr.t))
            elif attr.type == _TENSORS:
                value = ";".join(_flat(to_array(t)) for t in attr.tensors)
            else:
                continue
            lines.append(f"attr {attr.name} {value}")
        for position, name in enumerate(node.input):
            if name in initializers:
                lines.append(f"input {position} {_flat(to_array(initializers[name]))}")
    return hashlib.sha256(("\n".join(lines) + "\n").encode("utf-8")).hexdigest()
