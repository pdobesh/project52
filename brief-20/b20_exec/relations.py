"""Table (and code) changes used by the verification relations.

Standard library only: the same module runs in the local backend and in the analyst Lambda.
Nothing here executes or imports the submitted program.

A table is CSV text (header row, LF). Cells that a relation does not change keep their bytes.
Every random choice is derived with SHA-256 from (table_set_id, relation_index), never from the
program, so a corrected program gets the same draw.

Dictionary fields read here (all optional unless a relation needs them):
  tables[]: name, key (column or list), lookup (bool), columns[]: name, unit, references ("t.c")
  cluster: "t.c" | null
  conversions[]: column "t.c", unit_column "t.c", units {label: size in a common base unit}
  pairs[]: [["t.c_a", "t.c_b"], ...]   columns of the two compared versions in a wide table
  sentinels[]: column "t.c", values [..]
"""
import ast
import csv
import hashlib
import io
import math
import re
import tokenize

RELATIONS = ("none", "dup_rows", "unit_scale", "swap_labels", "permute_outcome",
             "add_outside_population", "replay", "shuffle_rows", "rename_columns")

DIMENSIONLESS = {"", "1", "%", "pp", "percent", "percentage points", "percentage point",
                 "count", "share", "proportion", "fraction", "ratio"}
NO_UNIT_SCALE = {"count", "proportion", "rate", "score", "survival"}
# operations whose wide-table pairs are two compared versions (a before/after pair is not one)
COMPARING = {"compare_levels", "test_many", "test_sequential"}
RESERVED = {"answer", "finding", "n_used"}
# Column names that collide with DataFrame attributes cannot be renamed safely as attributes.
FRAME_ATTRS = {"values", "count", "mean", "sum", "size", "index", "columns", "shape", "name",
               "rank", "median", "std", "var", "min", "max", "mode", "items", "keys", "all",
               "any", "flags", "dtype", "dtypes", "plot", "apply", "filter", "drop", "where"}


class RelationError(ValueError):
    pass


# ---------------------------------------------------------------- dictionary access

def split_ref(ref):
    """'table.column' -> (table, column); a bare name has no table."""
    if "." in ref:
        table, column = ref.split(".", 1)
        return table, column
    return None, ref


def column_info(dictionary):
    """{(table, column): column entry}."""
    out = {}
    for table in dictionary.get("tables", []):
        for column in table.get("columns", []):
            out[(table["name"], column["name"])] = column
    return out


def find_column(dictionary, ref):
    """Resolve 't.c' or a unique bare 'c' to (table, column); None when unknown."""
    table, column = split_ref(ref)
    info = column_info(dictionary)
    if table is not None:
        return (table, column) if (table, column) in info else None
    hits = [k for k in info if k[1] == column]
    return hits[0] if len(hits) == 1 else None


def table_keys(dictionary, table):
    for entry in dictionary.get("tables", []):
        if entry["name"] == table:
            key = entry.get("key") or []
            return [key] if isinstance(key, str) else [split_ref(k)[1] for k in key]
    return []


def references(dictionary):
    """{(table, column): (parent table, parent column)}; declared, else by matching key name."""
    info = column_info(dictionary)
    out = {}
    for (table, column), entry in info.items():
        if entry.get("references"):
            out[(table, column)] = split_ref(entry["references"])
    for parent in [t["name"] for t in dictionary.get("tables", [])]:
        keys = table_keys(dictionary, parent)
        if len(keys) != 1:
            continue
        for (table, column) in info:
            if table != parent and column == keys[0] and (table, column) not in out:
                out[(table, column)] = (parent, keys[0])
    return out


def cluster_ref(dictionary):
    cluster = dictionary.get("cluster")
    if isinstance(cluster, (list, tuple)):
        cluster = cluster[0] if cluster else None
    if isinstance(cluster, dict):
        cluster = cluster.get("column")
    return find_column(dictionary, cluster) if cluster else None


def sentinel_values(dictionary, ref):
    """Declared special values of the column (table, column)."""
    values = []
    for entry in dictionary.get("sentinels", []) or []:
        if find_column(dictionary, entry["column"]) == ref:
            values.extend(entry.get("values", []))
    return values


def conversion_for(dictionary, ref):
    """Conversion with a unit column that applies to (table, column), or None."""
    for entry in dictionary.get("conversions", []) or []:
        if entry.get("unit_column") and find_column(dictionary, entry["column"]) == ref:
            return entry
    return None


def declared_pairs(dictionary):
    out = []
    for pair in dictionary.get("pairs", []) or []:
        a, b = find_column(dictionary, pair[0]), find_column(dictionary, pair[1])
        if a and b and a[0] == b[0]:
            out.append((a, b))
    return out


def _is_dimensionless(unit):
    return str(unit or "").strip().lower() in DIMENSIONLESS


# ---------------------------------------------------------------- planning (no table needed)

def uses_random(code):
    """True when the program draws random numbers (its repeats on changed data are not comparable).

    An import alone does not count: the imported name has to be read, or the program has to reach a
    random attribute. A star import of a random module cannot be followed and counts.
    """
    try:
        tree = ast.parse(code)
    except SyntaxError:
        return False
    bound = set()  # names under which an import makes a source of randomness reachable
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for a in node.names:
                if a.name == "random":
                    bound.add(a.asname or a.name)
                elif a.name.startswith("numpy.random") and a.asname:
                    bound.add(a.asname)  # without "as" a use reads numpy.random, seen below
        elif isinstance(node, ast.ImportFrom):
            for a in node.names:
                if node.module in ("random", "numpy.random"):
                    if a.name == "*":
                        return True
                    bound.add(a.asname or a.name)
                elif node.module in ("b20_rt", "numpy"):
                    if a.name in ("rng", "random"):
                        bound.add(a.asname or a.name)
                    elif a.name == "*":
                        bound.update(("rng", "random"))
    for node in ast.walk(tree):
        if isinstance(node, ast.Name):
            if node.id in bound and isinstance(node.ctx, ast.Load):
                return True
        elif isinstance(node, ast.Attribute):
            if node.attr in ("rng", "random", "default_rng", "sample"):
                return True
    return False


def plan_relation(relation, contract, dictionary, code=None):
    """What the relation would do. Returns {applicable, reason, mode, factor, column}."""
    if relation not in RELATIONS:
        raise RelationError("unknown relation")
    plan = {"applicable": True, "reason": None, "mode": None, "factor": 1, "column": None}

    def no(reason):
        plan.update(applicable=False, reason=reason)
        return plan

    groups = contract.get("groups")
    population = contract.get("population") or {}
    measure = contract.get("measure") or {}
    outcome = [r for r in (find_column(dictionary, c) for c in contract.get("outcome", [])) if r]

    if relation == "unit_scale":
        if any(conversion_for(dictionary, ref) for ref in outcome):
            plan["mode"] = "reexpress"
            return plan
        # the statistic "survival" with a unit of time is a survival time, which scales
        time = contract.get("operation") == "time_to_event" \
            and not _is_dimensionless(contract.get("unit"))
        if measure.get("statistic") in NO_UNIT_SCALE and not time:
            return no("statistic_has_no_unit")
        include = [find_column(dictionary, c["column"]) for c in population.get("include", [])]
        if any(ref in include for ref in outcome):
            return no("population_rule_on_outcome")
        if not outcome:
            return no("no_outcome")
        info = column_info(dictionary)
        answer_unit = contract.get("unit")
        plan.update(mode="scale", factor=4, column=outcome[0][1])
        if measure.get("contrast") == "ratio" or _is_dimensionless(answer_unit):
            plan["answer_factor"] = 1
        else:
            plan["answer_factor"] = 4
        if all(info[ref].get("type") in ("str", "string", "category", "bool") for ref in outcome):
            return no("outcome_not_numeric")
    elif relation == "swap_labels":
        if (contract.get("test") or {}).get("sides") == 1:
            return no("one_sided_test")
        if groups:
            plan.update(mode="groups", column=split_ref(groups["column"])[1])
        elif declared_pairs(dictionary) and contract.get("operation") in COMPARING:
            plan["mode"] = "pairs"
        else:
            return no("no_groups")
    elif relation == "permute_outcome":
        if not outcome:
            return no("no_outcome")
        if not groups and declared_pairs(dictionary) and contract.get("operation") in COMPARING:
            plan["mode"] = "pairs"
        else:
            plan.update(mode="outcome", column=outcome[0][1])
    elif relation == "add_outside_population":
        if not population.get("include"):
            return no("no_population_rule")
    elif relation == "rename_columns":
        if code is None:
            return no("no_code")
    return plan


# ---------------------------------------------------------------- CSV

def parse_table(text):
    rows = list(csv.reader(io.StringIO(text, newline="")))
    if not rows:
        raise RelationError("empty table")
    return rows[0], rows[1:]


def write_table(header, rows):
    out = io.StringIO(newline="")
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(header)
    writer.writerows(rows)
    return out.getvalue()


def _number(cell):
    try:
        value = float(cell)
    except (TypeError, ValueError):
        return None
    return value if math.isfinite(value) else None


def _same(cell, value):
    """Cell text equals a declared value (numbers compare numerically, bools are 0/1)."""
    if value is None:
        return cell == ""
    if isinstance(value, bool):
        value = int(value)
    if isinstance(value, (int, float)):
        return _number(cell) == float(value)
    return cell == str(value)


def _format(value, like=""):
    if value == int(value) and "." not in like:
        return str(int(value))
    text = "%.6f" % value
    return "0.000000" if text == "-0.000000" else text


def _draw(table_set_id, relation_index, salt, n):
    """A permutation of range(n) fixed by the table set and the relation index."""
    base = "%s/%d/%s/" % (table_set_id, relation_index, salt)
    return sorted(range(n), key=lambda i: hashlib.sha256((base + str(i)).encode()).digest())


class _Table:
    def __init__(self, text):
        self.header, self.rows = parse_table(text)

    def col(self, name):
        try:
            return self.header.index(name)
        except ValueError:
            raise RelationError("column missing in table")

    def text(self):
        return write_table(self.header, self.rows)


# ---------------------------------------------------------------- population

def _matches(cell, op, value):
    if op == "not_null":
        return cell != ""
    if cell == "":
        return op == "ne"
    if op == "eq":
        return _same(cell, value)
    if op == "ne":
        return not _same(cell, value)
    if op == "in":
        return any(_same(cell, v) for v in value)
    a, b = _number(cell), _number(value)
    if a is None or b is None:
        a, b = cell, str(value)
    return {"lt": a < b, "le": a <= b, "gt": a > b, "ge": a >= b}[op]


def _base_table(contract, tables):
    name = (contract.get("population") or {}).get("table")
    if name not in tables:
        raise RelationError("population table missing")
    return name


def _population_rows(tables, contract, dictionary):
    base = _base_table(contract, tables)
    table = tables[base]
    keep = list(range(len(table.rows)))
    for rule in (contract.get("population") or {}).get("include", []):
        ref = find_column(dictionary, rule["column"])
        if not ref or ref[0] != base:
            continue  # a rule on a joined table is not applied here
        j = table.col(ref[1])
        keep = [i for i in keep if _matches(table.rows[i][j], rule["op"], rule.get("value"))]
    return base, keep


# ---------------------------------------------------------------- unit duplication helpers

def _lookup_tables(tables, dictionary):
    """Code lists: marked as lookup, or tiny parents of much larger tables."""
    lookups = {t["name"] for t in dictionary.get("tables", []) if t.get("lookup")}
    for (child, _), (parent, _) in references(dictionary).items():
        if child in tables and parent in tables:
            n = len(tables[parent].rows)
            if n <= 10 and len(tables[child].rows) >= 10 * n:
                lookups.add(parent)
    return lookups


def _identity_columns(tables, dictionary):
    """{table: [(column, id space)]}: the key columns a copied unit gets new values in."""
    refs = references(dictionary)
    cluster = cluster_ref(dictionary)
    lookups = _lookup_tables(tables, dictionary)
    out = {}
    for name in tables:
        if name in lookups:
            continue
        keys = table_keys(dictionary, name)
        columns = []
        for (child, column), parent in refs.items():
            if child == name and parent[0] not in lookups and (child, column) != cluster:
                columns.append((column, parent))
        if len(keys) == 1:
            if (name, keys[0]) != cluster and keys[0] not in [c for c, _ in columns]:
                columns.append((keys[0], (name, keys[0])))
        elif keys and not columns and (name, keys[0]) != cluster:
            columns.append((keys[0], (name, keys[0])))
        out[name] = columns
    return out


def _new_ids(tables, identity):
    """A function (id space, old value) -> new value that no table already holds."""
    values = {}
    for name, columns in identity.items():
        for column, space in columns:
            j = tables[name].col(column)
            values.setdefault(space, set()).update(row[j] for row in tables[name].rows)
    offsets = {}
    for space, seen in values.items():
        numbers = [_number(v) for v in seen if v != ""]
        if numbers and all(n is not None and n == int(n) for n in numbers):
            offsets[space] = int(max(numbers))

    def new(space, old):
        if old == "":
            return old
        if space in offsets:
            return str(int(float(old)) + offsets[space])
        candidate = old + "_d"
        while candidate in values[space]:
            candidate += "d"
        return candidate

    return new


# ---------------------------------------------------------------- relations

def _dup_rows(tables, contract, dictionary, **_):
    identity = _identity_columns(tables, dictionary)
    new = _new_ids(tables, identity)
    for name, columns in identity.items():
        table = tables[name]
        copies = []
        for row in table.rows:
            copy = list(row)
            for column, space in columns:
                j = table.col(column)
                copy[j] = new(space, copy[j])
            copies.append(copy)
        table.rows = table.rows + copies


def _unit_scale(tables, contract, dictionary, plan, table_set_id, relation_index, **_):
    info = column_info(dictionary)
    outcome = [r for r in (find_column(dictionary, c) for c in contract.get("outcome", [])) if r]
    if plan["mode"] == "reexpress":
        for ref in outcome:
            conversion = conversion_for(dictionary, ref)
            if not conversion:
                continue
            table = tables[ref[0]]
            j = table.col(ref[1])
            u = table.col(split_ref(conversion["unit_column"])[1])
            units = conversion["units"]
            labels = sorted(units)
            special = sentinel_values(dictionary, ref)
            usable = [i for i, row in enumerate(table.rows)
                      if row[u] in units and _number(row[j]) is not None
                      and not any(_same(row[j], s) for s in special)]
            order = _draw(table_set_id, relation_index, "unit", len(usable))
            for i in [usable[k] for k in order[: (len(usable) + 1) // 2]]:
                row = table.rows[i]
                old = row[u]
                other = labels[(labels.index(old) + 1) % len(labels)]
                row[j] = _format(_number(row[j]) * units[old] / units[other], ".")
                row[u] = other
        return
    wanted = {str(info[r].get("unit") or "").strip().lower() for r in outcome}
    wanted -= DIMENSIONLESS
    targets = set(outcome)
    for ref, entry in info.items():
        if str(entry.get("unit") or "").strip().lower() in wanted:
            targets.add(ref)
    targets = [t for t in sorted(targets) if t[0] in tables]

    def collides(factor):
        for ref in targets:
            special = [s for s in sentinel_values(dictionary, ref) if isinstance(s, (int, float))]
            j = tables[ref[0]].col(ref[1])
            for row in tables[ref[0]].rows:
                value = _number(row[j])
                if value is not None and value not in special and value * factor in special:
                    return True
        return False

    factor = 4
    if collides(factor):
        factor = 8
        if collides(factor):
            plan.update(applicable=False, reason="factor_hits_special_value")
            return
    if plan.get("answer_factor", 1) != 1:
        plan["answer_factor"] = factor
    plan["factor"] = factor
    for ref in targets:
        table = tables[ref[0]]
        j = table.col(ref[1])
        special = sentinel_values(dictionary, ref)
        for row in table.rows:
            value = _number(row[j])
            if value is None or any(_same(row[j], s) for s in special):
                continue
            row[j] = _format(value * factor, row[j])


def _swap_cells(row, i, j):
    row[i], row[j] = row[j], row[i]


def _swap_labels(tables, contract, dictionary, plan, **_):
    if plan["mode"] == "pairs":
        for a, b in declared_pairs(dictionary):
            table = tables[a[0]]
            i, j = table.col(a[1]), table.col(b[1])
            for row in table.rows:
                _swap_cells(row, i, j)
        return
    groups = contract["groups"]
    ref = find_column(dictionary, groups["column"])
    if not ref:
        raise RelationError("unknown group column")
    table = tables[ref[0]]
    j = table.col(ref[1])
    one = [r[j] for r in table.rows if _same(r[j], groups["compare"])]
    two = [r[j] for r in table.rows if _same(r[j], groups["reference"])]
    if not one or not two:
        plan.update(applicable=False, reason="group_value_absent")
        return
    for row in table.rows:
        if _same(row[j], groups["compare"]):
            row[j] = two[0]
        elif _same(row[j], groups["reference"]):
            row[j] = one[0]


def _permute_outcome(tables, contract, dictionary, plan, table_set_id, relation_index, **_):
    if plan["mode"] == "pairs":
        for a, b in declared_pairs(dictionary):
            table = tables[a[0]]
            i, j = table.col(a[1]), table.col(b[1])
            # one draw per row, shared by all pairs
            order = _draw(table_set_id, relation_index, "pairs", len(table.rows))
            for k in order[: len(order) // 2]:
                _swap_cells(table.rows[k], i, j)
        return
    base, population = _population_rows(tables, contract, dictionary)
    table = tables[base]
    groups = contract.get("groups")
    gref = find_column(dictionary, groups["column"]) if groups else None
    g = table.col(gref[1]) if gref and gref[0] == base else None
    cluster = cluster_ref(dictionary)

    # 1) move whole clusters between groups
    if g is not None and cluster and cluster[0] == base and table_keys(dictionary, base) != [cluster[1]]:
        c = table.col(cluster[1])
        labels = {}
        for i in population:
            labels.setdefault(table.rows[i][c], set()).add(table.rows[i][g])
        if labels and all(len(v) == 1 for v in labels.values()):
            names = sorted(labels)
            current = [next(iter(labels[n])) for n in names]
            order = _draw(table_set_id, relation_index, "cluster", len(names))
            assigned = {names[k]: current[order[k]] for k in range(len(names))}
            for i in population:
                table.rows[i][g] = assigned[table.rows[i][c]]
            return

    # 2) swap labels inside matched sets (one row per group and unit)
    if g is not None:
        units = [find_column(dictionary, u) for u in contract.get("unit_of_analysis", [])]
        cols = [table.col(r[1]) for r in units if r and r[0] == base and r[1] != gref[1]]
        if cols and len(cols) < len(units):
            matched = {}
            for i in population:
                matched.setdefault(tuple(table.rows[i][x] for x in cols), []).append(i)
            if all(len(v) == 2 and table.rows[v[0]][g] != table.rows[v[1]][g] for v in matched.values()):
                names = sorted(matched)
                order = _draw(table_set_id, relation_index, "matched", len(names))
                for k in order[: len(order) // 2]:
                    a, b = matched[names[k]]
                    table.rows[a][g], table.rows[b][g] = table.rows[b][g], table.rows[a][g]
                return

    # 3) shuffle the outcome columns together, inside strata of the adjustment columns
    outcome = [r for r in (find_column(dictionary, o) for o in contract.get("outcome", [])) if r]
    info = column_info(dictionary)
    by_table = {}
    for ref in outcome:
        by_table.setdefault(ref[0], []).append(ref)
    for name, refs in sorted(by_table.items()):
        target = tables[name]
        rows = population if name == base else range(len(target.rows))
        partners = []  # a before/after pair of the dictionary moves with its outcome column
        for a, b in declared_pairs(dictionary):
            partners += [other for one, other in ((a, b), (b, a))
                         if one in refs and other not in refs]
        moved = [target.col(r[1]) for r in refs + partners]
        for ref in refs:
            conversion = conversion_for(dictionary, ref)
            if conversion:  # the unit label travels with its value
                moved.append(target.col(split_ref(conversion["unit_column"])[1]))
        strata_cols = []
        for adjust in contract.get("adjust_for", []):
            ref = find_column(dictionary, adjust)
            if ref and ref[0] == name and info[ref].get("type") not in ("float", "number"):
                j = target.col(ref[1])
                if len({r[j] for r in target.rows}) <= 50:
                    strata_cols.append(j)
        strata = {}
        for i in rows:
            strata.setdefault(tuple(target.rows[i][x] for x in strata_cols), []).append(i)
        for key, members in sorted(strata.items()):
            values = [[target.rows[i][j] for j in moved] for i in members]
            order = _draw(table_set_id, relation_index, "outcome/%s/%s" % (name, key), len(members))
            for position, i in enumerate(members):
                for j, value in zip(moved, values[order[position]]):
                    target.rows[i][j] = value


def _violating_value(table, j, rule):
    """A value of the column that breaks the rule, preferably one that occurs."""
    op, value = rule["op"], rule.get("value")
    seen = sorted({r[j] for r in table.rows if r[j] != ""})
    for cell in seen:
        if not _matches(cell, op, value):
            return cell
    if op == "not_null":
        return ""
    if op == "ne":
        return _format(float(value)) if isinstance(value, (int, float)) else str(value)
    values = value if op == "in" else [value]
    numbers = [_number(v) for v in values]
    if all(n is not None for n in numbers):
        candidate = {"lt": numbers[0], "le": numbers[0] + 1, "gt": numbers[0],
                     "ge": numbers[0] - 1}.get(op, max(numbers) + 1)
        text = _format(float(candidate))
    else:
        base = str(values[0])
        text = {"lt": base, "le": base + "x", "gt": base, "ge": ""}.get(op, base + "_x")
    return None if _matches(text, op, value) else text


def _add_outside_population(tables, contract, dictionary, plan, table_set_id, relation_index, **_):
    base, population = _population_rows(tables, contract, dictionary)
    table = tables[base]
    broken = None
    for rule in contract["population"]["include"]:
        ref = find_column(dictionary, rule["column"])
        if not ref or ref[0] != base:
            continue
        value = _violating_value(table, table.col(ref[1]), rule)
        if value is not None:
            broken = (table.col(ref[1]), value)
            break
    if broken is None or not population:
        plan.update(applicable=False, reason="no_rule_to_break")
        return
    identity = _identity_columns(tables, dictionary)
    new = _new_ids(tables, identity)
    outcome = [r for r in (find_column(dictionary, o) for o in contract.get("outcome", [])) if r]

    def highest(name, rows):
        """{column index: (value, unit cells)} with the highest ordinary outcome."""
        out = {}
        target = tables[name]
        for ref in outcome:
            if ref[0] != name:
                continue
            j = target.col(ref[1])
            special = sentinel_values(dictionary, ref)
            conversion = conversion_for(dictionary, ref)
            u = target.col(split_ref(conversion["unit_column"])[1]) if conversion else None
            best = None
            for i in rows:
                row = target.rows[i]
                value = _number(row[j])
                if value is None or any(_same(row[j], s) for s in special):
                    continue
                size = value * conversion["units"].get(row[u], 1) if conversion else value
                if best is None or size > best[0]:
                    best = (size, {j: row[j]} if u is None else {j: row[j], u: row[u]})
            if best:
                out.update(best[1])
        return out

    top = highest(base, population)
    count = min(len(population), max(5, int(math.ceil(0.1 * len(population)))))
    order = _draw(table_set_id, relation_index, "outside", len(population))
    chosen = [population[k] for k in order[:count]]
    own_key = {column: space for column, space in identity.get(base, []) if space[0] == base}
    linked = {}
    copies = []
    for i in chosen:
        row = list(table.rows[i])
        for column, space in identity.get(base, []):
            j = table.col(column)
            if space[0] == base:
                linked.setdefault(space, set()).add(row[j])
            row[j] = new(space, row[j]) if space[0] == base else row[j]
        for j, value in top.items():
            row[j] = value
        row[broken[0]] = broken[1]
        copies.append(row)
    table.rows = table.rows + copies
    # child rows of the copied units come along
    for name, columns in identity.items():
        if name == base:
            continue
        target = tables[name]
        for column, space in columns:
            if space[0] != base or space[1] not in own_key:
                continue
            j = target.col(column)
            child_top = highest(name, range(len(target.rows)))
            extra = []
            for row in target.rows:
                if row[j] in linked.get(space, ()):
                    copy = list(row)
                    copy[j] = new(space, copy[j])
                    for other, other_space in columns:
                        if other_space == (name, other):
                            k = target.col(other)
                            copy[k] = new(other_space, copy[k])
                    for k, value in child_top.items():
                        copy[k] = value
                    extra.append(copy)
            target.rows = target.rows + extra


def _shuffle_rows(tables, table_set_id, relation_index, **_):
    for name, table in tables.items():
        order = _draw(table_set_id, relation_index, "shuffle/" + name, len(table.rows))
        table.rows = [table.rows[i] for i in order]


# ---------------------------------------------------------------- rename_columns

def _new_name(column):
    return "col_" + hashlib.sha256(column.encode()).hexdigest()[:8]


def _rename_code(code, mapping):
    """Rewrite string literals and attribute names that are exactly a column name."""
    tokens = list(tokenize.generate_tokens(io.StringIO(code).readline))
    edits = []
    previous = None
    for index, token in enumerate(tokens):
        if token.type == tokenize.STRING:
            try:
                value = ast.literal_eval(token.string)
            except (ValueError, SyntaxError):
                value = None
            if isinstance(value, str):
                new = mapping.get(value, value)
                if "~" in value:
                    for old, name in mapping.items():
                        new = re.sub(r"\b%s\b" % re.escape(old), name, new)
                if new != value:
                    edits.append((token.start, token.end, repr(new)))
        elif token.type == tokenize.NAME and token.string in mapping:
            following = tokens[index + 1].string if index + 1 < len(tokens) else ""
            if previous == "." and following != "(":
                edits.append((token.start, token.end, mapping[token.string]))
        if token.type not in (tokenize.NL, tokenize.COMMENT):
            previous = token.string
    lines = code.splitlines(True)
    for (row, col), (end_row, end_col), text in reversed(edits):
        if row != end_row:
            lines[row - 1:end_row] = [lines[row - 1][:col] + text + lines[end_row - 1][end_col:]]
        else:
            lines[row - 1] = lines[row - 1][:col] + text + lines[row - 1][end_col:]
    return "".join(lines)


def _rename_value(value, refs):
    if isinstance(value, str):
        return refs.get(value, value)
    if isinstance(value, list):
        return [_rename_value(v, refs) for v in value]
    if isinstance(value, dict):
        return {k: _rename_value(v, refs) for k, v in value.items()}
    return value


def _rename_columns(tables, contract, code, plan):
    names = sorted({c for t in tables.values() for c in t.header})
    cells = {cell for t in tables.values() for row in t.rows for cell in row}
    table_names = set(tables)
    attributes = {n.attr for n in ast.walk(ast.parse(code)) if isinstance(n, ast.Attribute)}
    for name in names:
        if name in cells or name in table_names or name in RESERVED:
            plan.update(applicable=False, reason="name_is_also_a_value")
            return contract, code
        if name in FRAME_ATTRS and name in attributes:
            plan.update(applicable=False, reason="name_is_a_frame_attribute")
            return contract, code
    mapping = {n: _new_name(n) for n in names}
    refs = {}
    for name, table in tables.items():
        for column in table.header:
            refs["%s.%s" % (name, column)] = "%s.%s" % (name, mapping[column])
        table.header = [mapping[c] for c in table.header]
    return _rename_value(contract, refs), _rename_code(code, mapping)


_APPLY = {"dup_rows": _dup_rows, "unit_scale": _unit_scale, "swap_labels": _swap_labels,
          "permute_outcome": _permute_outcome,
          "add_outside_population": _add_outside_population, "shuffle_rows": _shuffle_rows}


def apply_relation(relation, *, tables, contract, dictionary, table_set_id,
                   relation_index=0, code=None):
    """Return {'tables', 'contract', 'code', 'info'}; inputs are not modified.

    tables: {name: CSV text}. info is the plan, with the factor actually used. When
    info['applicable'] is false the tables, contract and code come back unchanged.
    """
    plan = plan_relation(relation, contract, dictionary, code)
    out = {"tables": dict(tables), "contract": contract, "code": code, "info": plan}
    if not plan["applicable"] or relation in ("none", "replay"):
        return out
    parsed = {name: _Table(text) for name, text in tables.items()}
    try:
        if relation == "rename_columns":
            new_contract, new_code = _rename_columns(parsed, contract, code, plan)
        else:
            _APPLY[relation](tables=parsed, contract=contract, dictionary=dictionary, plan=plan,
                             table_set_id=table_set_id, relation_index=relation_index)
            new_contract, new_code = contract, code
    except (KeyError, IndexError, TypeError) as error:
        raise RelationError("relation could not be applied") from error
    if plan["applicable"]:
        out.update(tables={n: t.text() for n, t in parsed.items()},
                   contract=new_contract, code=new_code)
    return out
