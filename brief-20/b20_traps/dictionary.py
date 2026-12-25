"""The public data dictionary: the same keys in all 14 families (traps/README.md, section 3)."""


def column(name, kind, description, unit="", references=""):
    return {"name": name, "type": kind, "unit": unit, "description": description,
            "references": references}


def table(name, key, columns, lookup=False):
    return {"name": name, "key": key, "lookup": lookup, "columns": columns}


def make(tables, population, *, sentinels=(), flags=(), cluster=None, causal_graph=(),
         conversions=(), pairs=(), design="", alpha=None, sides=None, scope=""):
    return {
        "tables": list(tables), "population": population, "sentinels": list(sentinels),
        "flags": list(flags), "cluster": cluster,
        "causal_graph": [{"from": a, "to": b} for a, b in causal_graph],
        "conversions": list(conversions), "pairs": [list(p) for p in pairs], "design": design,
        "decision_rule": {"alpha": alpha, "sides": sides, "scope": scope},
    }
