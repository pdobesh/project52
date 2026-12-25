"""Facts read from the syntax tree of a submitted program. It is never imported or executed."""
import ast
import re

FRAME_METHODS = {"copy", "merge", "join", "sort_values", "dropna", "query", "drop_duplicates",
                 "reset_index", "assign", "rename", "sample", "head", "set_index", "fillna",
                 "replace", "astype"}
COLUMN_METHODS = {"groupby", "merge", "join", "sort_values", "drop_duplicates", "pivot",
                  "pivot_table", "set_index", "agg", "aggregate", "value_counts", "dropna",
                  "melt", "crosstab", "nunique"}
JOIN_KEYWORDS = {"on", "left_on", "right_on"}


def _call_name(node):
    func = node.func
    if isinstance(func, ast.Name):
        return func.id
    if isinstance(func, ast.Attribute):
        return func.attr
    return None


def _literal_strings(node):
    out = []
    for child in ast.walk(node):
        if isinstance(child, ast.Constant) and isinstance(child.value, str):
            out.append(child.value)
    return out


def _number(node):
    """Value of a numeric constant expression, or None."""
    if isinstance(node, ast.Constant):
        if isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
            return float(node.value)
        return None
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)):
        value = _number(node.operand)
        return None if value is None else (-value if isinstance(node.op, ast.USub) else value)
    if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Mult, ast.Div)):
        a, b = _number(node.left), _number(node.right)
        if a is None or b is None or (isinstance(node.op, ast.Div) and b == 0):
            return None
        return a * b if isinstance(node.op, ast.Mult) else a / b
    return None


class CodeFacts:
    def __init__(self, code):
        self.tree = ast.parse(code)
        self.assigned = {}   # name -> [value expression]
        self._collect_assignments()

    # -------------------------------------------------- names
    def _bind(self, target, value):
        if isinstance(target, ast.Name):
            self.assigned.setdefault(target.id, []).append(value)
        elif isinstance(target, (ast.Tuple, ast.List)):
            if isinstance(value, (ast.Tuple, ast.List)) and len(value.elts) == len(target.elts):
                for t, v in zip(target.elts, value.elts):
                    self._bind(t, v)

    def _collect_assignments(self):
        for node in ast.walk(self.tree):
            if isinstance(node, ast.Assign):
                for target in node.targets:
                    self._bind(target, node.value)
            elif isinstance(node, (ast.AnnAssign, ast.AugAssign)) and node.value is not None:
                self._bind(node.target, node.value)
            elif isinstance(node, (ast.For, ast.comprehension)):
                if isinstance(node.iter, (ast.List, ast.Tuple)):
                    for element in node.iter.elts:
                        self._bind(node.target, element)
                elif isinstance(node.iter, ast.Name):
                    for value in list(self.assigned.get(node.iter.id, [])):
                        if isinstance(value, (ast.List, ast.Tuple)):
                            for element in value.elts:
                                self._bind(node.target, element)

    def expand(self, node, seen=None):
        """The node and every expression its names were assigned from."""
        seen = set() if seen is None else seen
        for child in ast.walk(node):
            yield child
            if isinstance(child, ast.Name) and child.id not in seen:
                seen.add(child.id)
                for value in self.assigned.get(child.id, []):
                    yield from self.expand(value, seen)

    def keys_of(self, node, seen=frozenset()):
        """Strings a subscript key or argument stands for: literals, lists, named constants."""
        if isinstance(node, ast.Constant):
            return {node.value} if isinstance(node.value, str) else set()
        if isinstance(node, (ast.List, ast.Tuple, ast.Set)):
            out = set()
            for element in node.elts:
                out |= self.keys_of(element, seen)
            return out
        if isinstance(node, ast.Call) and _call_name(node) == "next" and node.args \
                and isinstance(node.args[0], ast.GeneratorExp):
            # next(c for c in ("a", "b") if c in df.columns): any of the listed names
            return self.keys_of(node.args[0].generators[0].iter, seen)
        if isinstance(node, ast.Name) and node.id not in seen:
            out = set()
            for value in self.assigned.get(node.id, []):
                if isinstance(value, (ast.Constant, ast.List, ast.Tuple, ast.Name, ast.Call)):
                    out |= self.keys_of(value, seen | {node.id})
            return out
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
            if isinstance(node.left, (ast.List, ast.Name)):
                return self.keys_of(node.left, seen) | self.keys_of(node.right, seen)
        return set()

    def _subscript_keys(self, node):
        key = node.slice
        base = node.value
        if isinstance(base, ast.Attribute) and base.attr in ("loc", "at"):
            if isinstance(key, ast.Tuple) and len(key.elts) == 2:
                return self.keys_of(key.elts[1])
            return set()
        return self.keys_of(key)

    # -------------------------------------------------- column use
    def used_columns(self, roots=None, follow=False):
        """Names used as a column: index, loc, groupby, on, by, attribute or formula."""
        out = set()
        nodes = []
        for root in roots if roots is not None else [self.tree]:
            nodes.extend(self.expand(root) if follow else ast.walk(root))
        called = {id(n.func) for n in nodes if isinstance(n, ast.Call)}
        for node in nodes:
            if isinstance(node, ast.Subscript):
                out |= self._subscript_keys(node)
            elif isinstance(node, ast.Attribute) and id(node) not in called:
                out.add(node.attr)
            elif isinstance(node, ast.Call) and _call_name(node) in COLUMN_METHODS:
                for arg in list(node.args) + [k.value for k in node.keywords]:
                    out |= self.keys_of(arg)
                    if isinstance(arg, (ast.Dict, ast.Tuple, ast.List, ast.Call)):
                        out.update(_literal_strings(arg))
            elif isinstance(node, ast.Constant) and isinstance(node.value, str) and "~" in node.value:
                out.update(re.findall(r"[A-Za-z_]\w*", node.value))
        return out

    def join_columns(self):
        out = set()
        for node in ast.walk(self.tree):
            if isinstance(node, ast.Call) and _call_name(node) in ("merge", "join"):
                for keyword in node.keywords:
                    if keyword.arg in JOIN_KEYWORDS:
                        out |= self.keys_of(keyword.value)
        return out

    # -------------------------------------------------- calls
    def calls(self, name):
        return [n for n in ast.walk(self.tree) if isinstance(n, ast.Call) and _call_name(n) == name]

    def drop_masks(self):
        """One set of column names per b20_rt.drop call: the columns its mask names."""
        out = []
        for call in self.calls("drop"):
            func = call.func
            if isinstance(func, ast.Attribute):
                if not (isinstance(func.value, ast.Name) and func.value.id in self._runtime_names()):
                    continue
            mask = call.args[1] if len(call.args) > 1 else next(
                (k.value for k in call.keywords if k.arg == "mask"), None)
            if mask is None:
                continue
            frame = call.args[0] if call.args else None
            skip = {frame.id} if isinstance(frame, ast.Name) else set()
            out.append(self.used_columns([n for n in self.expand(mask, set(skip))
                                          if n is mask or isinstance(n, ast.expr)]))
        return out

    def _runtime_names(self):
        out = {"b20_rt"}
        for node in ast.walk(self.tree):
            if isinstance(node, ast.Import):
                out.update(a.asname for a in node.names if a.name == "b20_rt" and a.asname)
        return out

    def constant_answer(self):
        """True when emit(answer=...) is a constant or a name only ever bound to constants."""
        def constant(node, seen):
            if _number(node) is not None:
                return True
            if isinstance(node, ast.Call) and _call_name(node) in ("float", "int", "round"):
                return bool(node.args) and constant(node.args[0], seen)
            if isinstance(node, ast.Name) and node.id not in seen:
                values = self.assigned.get(node.id, [])
                return bool(values) and all(constant(v, seen | {node.id}) for v in values)
            return False

        for call in self.calls("emit"):
            for keyword in call.keywords:
                if keyword.arg == "answer" and constant(keyword.value, frozenset()):
                    return True
        return False

    def computes_interval(self):
        names = {"ppf", "isf", "conf_int", "confidence_interval", "tconfint_mean", "tconfint_diff",
                 "interval", "zconfint"}
        return any(_call_name(n) in names for n in ast.walk(self.tree) if isinstance(n, ast.Call))

    def numbers(self):
        out = set()
        for node in ast.walk(self.tree):
            value = _number(node)
            if value is not None:
                out.add(value)
        return out

    # -------------------------------------------------- special values
    def handles_special(self, column, values):
        """A comparison, isin or replace with a declared value, or a bound on the column."""
        wanted = {float(v) for v in values if isinstance(v, (int, float))}
        texts = {v for v in values if isinstance(v, str)}

        def mentions(node):
            for child in self.expand(node):
                if isinstance(child, ast.Constant):
                    if isinstance(child.value, str) and child.value in texts:
                        return True
                    if _number(child) in wanted:
                        return True
            return False

        for node in ast.walk(self.tree):
            if isinstance(node, ast.Compare):
                sides = [node.left] + node.comparators
                if any(mentions(s) for s in sides
                       if isinstance(s, (ast.Constant, ast.Name, ast.List, ast.Tuple, ast.Set,
                                         ast.UnaryOp))):
                    return True
                ordered = any(isinstance(o, (ast.Lt, ast.LtE, ast.Gt, ast.GtE)) for o in node.ops)
                bounded = any(_number(s) is not None or isinstance(s, ast.Name) for s in sides)
                if ordered and bounded and any(column in self.used_columns([s], follow=True)
                                               for s in sides):
                    return True
            elif isinstance(node, ast.Call) and _call_name(node) in ("isin", "replace", "mask",
                                                                     "where", "eq", "ne", "between"):
                if _call_name(node) == "between" and column in self.used_columns([node.func]):
                    return True
                if any(mentions(a) for a in list(node.args) + [k.value for k in node.keywords]):
                    return True
        return False

    # -------------------------------------------------- unknown columns
    def _is_load(self, node):
        return isinstance(node, ast.Call) and _call_name(node) == "load_table"

    def frame_names(self):
        """Names that only ever hold a loaded table or a row selection of one."""
        def is_frame(node, frames):
            if self._is_load(node):
                return True
            if isinstance(node, ast.Name):
                return node.id in frames
            if isinstance(node, ast.Subscript):
                base = node.value
                if isinstance(base, ast.Attribute) and base.attr in ("loc", "iloc"):
                    return is_frame(base.value, frames) and not isinstance(node.slice, ast.Tuple)
                return is_frame(base, frames) and not self.keys_of(node.slice) \
                    and isinstance(node.slice, (ast.Compare, ast.BinOp, ast.UnaryOp, ast.Name,
                                                ast.Call))
            if isinstance(node, ast.Call):
                name = _call_name(node)
                if name in ("drop", "look", "merge") and node.args and is_frame(node.args[0], frames):
                    return True
                if isinstance(node.func, ast.Attribute) and name in FRAME_METHODS:
                    return is_frame(node.func.value, frames)
            return False

        frames = set()
        while True:
            new = {name for name, values in self.assigned.items()
                   if any(is_frame(v, frames) for v in values)}
            if new <= frames:
                break
            frames |= new
        while True:
            bad = {n for n in frames if not all(is_frame(v, frames) for v in self.assigned[n])}
            if not bad:
                return frames
            frames -= bad

    def created_columns(self):
        out = set()
        for node in ast.walk(self.tree):
            if isinstance(node, ast.Subscript) and isinstance(node.ctx, ast.Store):
                out |= self._subscript_keys(node)
            elif isinstance(node, ast.Call):
                name = _call_name(node)
                if name in ("assign", "agg", "aggregate"):
                    out.update(k.arg for k in node.keywords if k.arg)
                for keyword in node.keywords:
                    if name == "rename" and isinstance(keyword.value, ast.Dict):
                        for value in keyword.value.values:
                            out |= self.keys_of(value)
                    elif name == "reset_index" and keyword.arg in ("name", "names"):
                        out |= self.keys_of(keyword.value)
        return out

    def frame_column_reads(self):
        """Column names read directly from a loaded table."""
        frames = self.frame_names()

        def on_frame(node):
            if isinstance(node, ast.Attribute) and node.attr == "loc":
                node = node.value
            return (isinstance(node, ast.Name) and node.id in frames) or self._is_load(node)

        out = set()
        for node in ast.walk(self.tree):
            if isinstance(node, ast.Subscript) and isinstance(node.ctx, ast.Load) \
                    and on_frame(node.value):
                out |= self._subscript_keys(node)
            elif isinstance(node, ast.Call) and _call_name(node) == "groupby" \
                    and isinstance(node.func, ast.Attribute) and on_frame(node.func.value):
                for arg in list(node.args) + [k.value for k in node.keywords if k.arg == "by"]:
                    out |= self.keys_of(arg)
        return out
