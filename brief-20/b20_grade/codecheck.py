"""Is a returned value computed, or typed into the call of ``emit``?

A check for mistakes (an agent copying a number from earlier output), not a boundary: a constant
that goes through a variable passes.
"""

from __future__ import annotations

import ast

_CONVERSIONS = frozenset({"abs", "bool", "float", "int", "round", "str"})


def _is_constant(node: ast.AST) -> bool:
    """True when the expression reads nothing: literals, operators and plain conversions on them."""
    if isinstance(node, ast.Constant):
        return True
    if isinstance(node, ast.UnaryOp):
        return _is_constant(node.operand)
    if isinstance(node, ast.BinOp):
        return _is_constant(node.left) and _is_constant(node.right)
    if isinstance(node, ast.BoolOp):
        return all(_is_constant(v) for v in node.values)
    if isinstance(node, ast.Compare):
        return _is_constant(node.left) and all(_is_constant(v) for v in node.comparators)
    if isinstance(node, ast.Call):
        return (isinstance(node.func, ast.Name) and node.func.id in _CONVERSIONS
                and all(_is_constant(a) for a in node.args)
                and all(_is_constant(k.value) for k in node.keywords))
    return False


def _emit_names(tree: ast.AST) -> set[str]:
    names = {"emit"}
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module == "b20_rt":
            names.update(a.asname or a.name for a in node.names if a.name == "emit")
    return names


def _is_emit(func: ast.AST, names: set[str]) -> bool:
    if isinstance(func, ast.Name):
        return func.id in names
    return isinstance(func, ast.Attribute) and func.attr == "emit"


def _arguments(call: ast.Call):
    """Name and expression of every argument passed by name, ``**{...}`` literals included."""
    for keyword in call.keywords:
        if keyword.arg is not None:
            yield keyword.arg, keyword.value
        elif isinstance(keyword.value, ast.Dict):
            for key, value in zip(keyword.value.keys, keyword.value.values):
                if isinstance(key, ast.Constant):
                    yield key.value, value


def typed_fields(code: str, fields) -> list[str]:
    """Those of ``fields`` that every call of ``emit`` passes as one and the same constant.

    Two branches that emit ``finding=True`` and ``finding=False`` are a computed finding, so
    constants that differ between calls do not count.
    """
    try:
        tree = ast.parse(code)
    except (SyntaxError, ValueError, RecursionError):
        return []
    names = _emit_names(tree)
    seen: dict[str, list[ast.AST]] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and _is_emit(node.func, names):
            for name, value in _arguments(node):
                seen.setdefault(name, []).append(value)
    return [
        field for field in fields
        if field in seen
        and all(_is_constant(v) for v in seen[field])
        and len({ast.dump(v) for v in seen[field]}) == 1
    ]
