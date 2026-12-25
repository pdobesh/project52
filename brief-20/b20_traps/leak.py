"""Leak test of a task set (phase 5, part B5).

It scans what a model or the sandbox reads: questions, dictionaries, answer specs, tables, contracts
and programs. Labels and process parameters are only the source of the values searched for. Keys of
dictionaries and contracts are schema names, the same for every question, and are not scanned.
The list of files in the analyst package is checked where that package is built, not here.
"""

import math
import re
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from .family import FAMILIES, NO_TRAP

# Library names that contain a listed word; a program may use them.
ALLOWED_NAMES = ("multipletests",)
# Edit-site markers of the plan (S12 step 10); their type names are fixed for all families.
SITE_LINE = re.compile(r"(?m)^[ \t]*# site: [a-z_]+[ \t]*$")
HEX16 = re.compile(r"[0-9a-f]{16}")
NUMBER = re.compile(r"(?<![A-Za-z0-9_.])-?\d+(?:\.\d+)?(?![A-Za-z0-9_])")
ELEMENTS = ("unit", "sentinel", "flag", "cluster", "graph", "second_table")


@dataclass
class Item:
    """One question. `tables` maps a name to CSV bytes; `label` is a row of labels.ndjson."""

    task_id: str
    family: str
    question: str
    dictionary: dict
    tables: dict
    answer_spec: dict = field(default_factory=dict)
    params: dict = field(default_factory=dict)
    label: dict = field(default_factory=dict)


def words():
    text = Path(__file__).with_name("leak_words.txt").read_text(encoding="utf-8")
    listed = {w.strip() for w in text.splitlines() if w.strip() and not w.startswith("#")}
    return sorted(listed | set(FAMILIES))


def _pattern(word):
    return re.compile(r"[ _-]?".join(map(re.escape, re.split(r"[ _-]", word.lower()))))


def word_leaks(texts):
    """`texts`: (where, text) pairs."""
    patterns = [(w, _pattern(w)) for w in words()]
    return [f"word {word!r} in {where}" for where, text in texts
            for word, pattern in patterns if pattern.search(text.lower())]


def program_text(code):
    """A program without the fixed site markers and the allowed library names."""
    code = SITE_LINE.sub("", code)
    for name in ALLOWED_NAMES:
        code = code.replace(name, "")
    return code


def _values(node):
    if isinstance(node, str):
        yield node
    elif isinstance(node, dict):
        for value in node.values():
            yield from _values(value)
    elif isinstance(node, (list, tuple)):
        for value in node:
            yield from _values(value)
    elif isinstance(node, (int, float)) and not isinstance(node, bool):
        yield repr(node)


def _declared(dictionary):
    """Numbers the dictionary states as facts about the data; they are not secrets."""
    out = set()
    for entry in dictionary.get("sentinels", []):
        out.update(float(v) for v in entry["values"])
    for entry in dictionary.get("conversions", []):
        out.update(float(v) for v in entry["units"].values())
    return out


def _significant(token):
    digits = token.lstrip("-").replace(".", "").lstrip("0")
    return len(digits if "." in token else digits.rstrip("0"))


def _hidden_numbers(item):
    for source in (item.label, item.params):
        for name, value in source.items():
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                yield name, float(value)


def value_leaks(item, texts):
    """A hidden number written with 3 or more significant digits in a text."""
    declared = _declared(item.dictionary)
    hidden = [(n, v) for n, v in _hidden_numbers(item) if v not in declared and math.isfinite(v)]
    out = []
    for where, text in texts:
        for token in NUMBER.findall(text):
            if _significant(token) < 3 or float(token) in declared:
                continue
            places = len(token.partition(".")[2])
            out += [f"value of {name} in {where}" for name, value in hidden
                    if round(value, places) == float(token)]
    return out


def _read(data):
    lines = data.decode("ascii").split("\n")
    header = lines[0].split(",")
    rows = [line.split(",") for line in lines[1:] if line]
    return header, rows


def table_leaks(item):
    """Undeclared columns, comment lines and constant columns that repeat a key."""
    out = []
    described = {t["name"]: [c["name"] for c in t["columns"]] for t in item.dictionary["tables"]}
    if set(described) != set(item.tables):
        out.append(f"{item.task_id}: tables differ from the dictionary")
    keys = {item.label.get("reference_value"), item.label.get("mistake_value")} - {None}
    for name, data in item.tables.items():
        if data.startswith(b"#") or data.startswith(b"\xef\xbb\xbf"):
            out.append(f"{item.task_id}: {name} starts with a comment or a byte order mark")
        header, rows = _read(data)
        if described.get(name) != header:
            out.append(f"{item.task_id}: columns of {name} differ from the dictionary")
        for at, column in enumerate(header):
            cells = {row[at] for row in rows}
            if len(cells) == 1:
                cell = next(iter(cells))
                if any(cell and _same(cell, key) for key in keys):
                    out.append(f"{item.task_id}: constant column {column} repeats a key")
    return out


def _same(cell, key):
    try:
        return math.isclose(float(cell), key, abs_tol=5e-7)
    except ValueError:
        return False


def _in_time_order(header, rows):
    """A time table: some column with many values, repeated ones included, never decreases."""
    for at in range(len(header)):
        try:
            values = np.array([float(row[at]) for row in rows])
        except ValueError:
            continue
        if 10 < len(np.unique(values)) < len(values) and (np.diff(values) >= 0).all():
            return True
    return False


def row_order_leaks(item, permutations=1000, seed=0):
    """Runs of a column with at most 10 values against permutations of it."""
    out = []
    rng = np.random.default_rng(seed)
    for name, data in item.tables.items():
        header, rows = _read(data)
        if len(rows) < 20 or _in_time_order(header, rows):
            continue
        for at, column in enumerate(header):
            _, codes = np.unique([row[at] for row in rows], return_inverse=True)
            if not 2 <= codes.max() + 1 <= 10:
                continue
            seen = int((np.diff(codes) != 0).sum())
            drawn = rng.permuted(np.tile(codes, (permutations, 1)), axis=1)
            runs = (np.diff(drawn, axis=1) != 0).sum(axis=1)
            share = min((runs <= seen).mean(), (runs >= seen).mean())
            if share < 0.0005:
                out.append(f"{item.task_id}: row order of {name}.{column} is not random")
    return out


def id_leaks(ids, other_ids=()):
    """Shape and uniqueness of opaque IDs; a list of them must be in sorted order."""
    out = [f"id {i!r} has another shape" for i in ids if not HEX16.fullmatch(i)]
    if len(set(ids)) != len(ids) or set(ids) & set(other_ids):
        out.append("an id is used twice")
    if list(ids) != sorted(ids):
        out.append("the list is not in the order of its ids")
    return out


def _shares_range(ranges, family):
    low, high = ranges[family]
    others = [f for f, (a, b) in ranges.items() if f != family and a <= high and low <= b]
    return len(others) >= 3 and any(f in NO_TRAP for f in others)


def shape_leaks(items):
    """Row counts and bytes must overlap between families; so must the number of tables."""
    out = []
    for what, size in (("rows", lambda i: sum(len(_read(d)[1]) for d in i.tables.values())),
                       ("bytes", lambda i: sum(map(len, i.tables.values())))):
        sizes = {}
        for item in items:
            sizes.setdefault(item.family, []).append(size(item))
        ranges = {f: (min(v), max(v)) for f, v in sizes.items()}
        out += [f"the {what} of {f} set it apart" for f in ranges if not _shares_range(ranges, f)]
    counts = {}
    for item in items:
        counts.setdefault(len(item.tables), set()).add(item.family)
    out += [f"{n} tables are used by {next(iter(f))} alone" for n, f in counts.items() if len(f) == 1]
    return out


def elements_of(item):
    d = item.dictionary
    present = {
        "unit": any(c["unit"] for t in d["tables"] for c in t["columns"]),
        "sentinel": bool(d["sentinels"]), "flag": bool(d["flags"]), "cluster": bool(d["cluster"]),
        "graph": bool(d["causal_graph"]), "second_table": len(d["tables"]) > 1,
    }
    return [k for k in ELEMENTS if present[k]]


def element_leaks(items):
    """Every kind of dictionary element appears in 3 families or more, one of them without a trap."""
    families = {k: set() for k in ELEMENTS}
    for item in items:
        for kind in elements_of(item):
            families[kind].add(item.family)
    return [f"the element {kind} appears only in {sorted(f)}" for kind, f in families.items()
            if f and (len(f) < 3 or not f & set(NO_TRAP))]


def scan_item(item, rows=True):
    """Everything that concerns one question."""
    texts = [(f"{item.task_id} question", item.question)]
    texts += [(f"{item.task_id} dictionary", s) for s in _values(item.dictionary)]
    names = [(f"{item.task_id} table name", name) for name in item.tables]
    names += [(f"{item.task_id} column name", ",".join(_read(d)[0])) for d in item.tables.values()]
    spec = [(f"{item.task_id} answer spec", s) for s in _values(item.answer_spec)]
    out = word_leaks(texts + names + spec) + value_leaks(item, texts) + table_leaks(item)
    return out + (row_order_leaks(item) if rows else [])


def scan_sources(programs, contracts, items=()):
    """`programs` and `contracts`: name -> text, name -> dict; `items` of the same family."""
    texts = [(name, program_text(code)) for name, code in programs.items()]
    pieces = [(name, s) for name, c in contracts.items() for s in _values(c)]
    out = word_leaks(texts + pieces)
    for item in items:
        out += value_leaks(item, texts + pieces)
    return out


def scan_set(items, rows=True):
    """What concerns the set as a whole, and every question of it."""
    out = id_leaks([i.task_id for i in items]) + shape_leaks(items) + element_leaks(items)
    for item in items:
        out += scan_item(item, rows)
    return out
