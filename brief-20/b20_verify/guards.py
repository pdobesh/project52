"""GRD checks: the data dictionary against the code, the log and the declaration. No execution."""
import re

from b20_exec import relations

from .contract import declared_columns
from .messages import finding


def check(ctx):
    _unknown_columns(ctx)
    _log_guards(ctx)
    _sentinels(ctx)
    _censoring(ctx)
    _cluster(ctx)
    if ctx.config["switches"]["GRD-07"]:
        _causal(ctx)
    if ctx.config["switches"]["GRD-08"]:
        _decision_rule(ctx)


def _unknown_columns(ctx):
    known = {c for _, c in relations.column_info(ctx.dictionary)} | ctx.facts.created_columns()
    unknown = sorted(c for c in ctx.facts.frame_column_reads() - known
                     if not (c.endswith(("_x", "_y")) and c[:-2] in known))
    ctx.record("GRD-01", [finding("GRD-01", column=c) for c in unknown])


def _log_guards(ctx):
    used = ctx.result_vars.get("n_used")
    empty = any(d.get("rows_after") == 0 for d in ctx.run_log.get("drops", [])) \
        or (used is not None and used <= 0)
    ctx.record("GRD-02", [finding("GRD-02")] if empty else [])
    bad = [finding("GRD-03", a=max(j["rows_left"], j["rows_right"]), b=j["rows_out"])
           for j in ctx.run_log.get("joins", [])
           if j["rows_out"] > max(j["rows_left"], j["rows_right"])]
    ctx.record("GRD-03", bad[:1])


def _sentinels(ctx):
    used = ctx.facts.used_columns()
    counts = ctx.profile.get("sentinels", {})
    bad = []
    for entry in ctx.dictionary.get("sentinels", []) or []:
        ref = relations.find_column(ctx.dictionary, entry["column"])
        if not ref or ref[1] not in used or not counts.get("%s.%s" % ref):
            continue
        if not ctx.facts.handles_special(ref[1], entry["values"]):
            bad.append(finding("GRD-04", column=ref[1]))
    ctx.record("GRD-04", bad)


def _is_censoring(entry):
    """Flags also mark row states; only an end of follow-up is censoring."""
    if "kind" in entry:
        return entry["kind"] == "censoring"
    return bool(re.search(r"censor|follow[- ]?up|still running", str(entry.get("meaning", "")), re.I))


def _planned_analyses(design):
    """Number of planned analyses, from a field or from the sentence of the design; None if unsaid."""
    if isinstance(design, dict):
        return design.get("planned_analyses")
    match = re.search(r"\b(one|a single|two|three|\d+) (?:planned )?analys[ei]s (?:was|were) planned",
                      str(design or ""), re.I)
    if not match:
        return None
    word = match.group(1).lower()
    return {"one": 1, "a single": 1, "two": 2, "three": 3}.get(word) or int(word)


def _censoring(ctx):
    used = ctx.facts.used_columns()
    counts = ctx.profile.get("censored_rows", {})
    declared = ctx.contract.get("censoring")
    bad = []
    for entry in ctx.dictionary.get("flags", []) or []:
        ref = relations.find_column(ctx.dictionary, entry["column"])
        if not ref or not _is_censoring(entry) or not counts.get("%s.%s" % ref):
            continue
        target = entry.get("applies_to")
        if target:
            targets = {relations.split_ref(target)[1]}
        else:
            keys = set(relations.table_keys(ctx.dictionary, ref[0]))
            targets = {c for t, c in relations.column_info(ctx.dictionary)
                       if t == ref[0] and c != ref[1] and c not in keys}
        if not targets & used:
            continue
        if ref[1] not in used or not declared or declared.get("method") == "ignore":
            bad.append(finding("GRD-05", column=ref[1]))
    ctx.record("GRD-05", bad)


def _cluster(ctx):
    cluster = relations.cluster_ref(ctx.dictionary)
    contract = ctx.contract
    needs = contract.get("test") is not None or ctx.is_width() \
        or contract.get("operation") == "score_holdout"
    if not cluster or not needs \
            or ctx.profile.get("max_rows_per_cluster", {}).get("%s.%s" % cluster, 0) <= 1:
        ctx.skip("GRD-06")
        return
    ignored = cluster[1] not in ctx.facts.used_columns()
    ctx.record("GRD-06", [finding("GRD-06", column=cluster[1])] if ignored else [])


# ---------------------------------------------------------------- GRD-07: causal graph

def _closure(start, edges):
    out, stack = set(), list(start)
    while stack:
        node = stack.pop()
        for a, b in edges:
            if a == node and b not in out:
                out.add(b)
                stack.append(b)
    return out


def _connected(x, y, given, edges):
    """d-connection of x and y given a set: paths in the moral graph of the ancestors."""
    reverse = [(b, a) for a, b in edges]
    keep = {x, y} | given
    keep |= _closure(keep, reverse)
    kept = [(a, b) for a, b in edges if a in keep and b in keep]
    links = {}
    parents = {}
    for a, b in kept:
        parents.setdefault(b, []).append(a)
        links.setdefault(a, set()).add(b)
        links.setdefault(b, set()).add(a)
    for group in parents.values():
        for a in group:
            links.setdefault(a, set()).update(p for p in group if p != a)
    seen, stack = {x}, [x]
    while stack:
        for node in links.get(stack.pop(), ()):
            if node == y:
                return True
            if node not in seen and node not in given:
                seen.add(node)
                stack.append(node)
    return False


def _causal(ctx):
    bare = lambda ref: relations.split_ref(ref)[1]
    edges = [(bare(e["from"]), bare(e["to"])) for e in ctx.dictionary.get("causal_graph", []) or []]
    nodes = {n for edge in edges for n in edge}
    contract = ctx.contract
    outcomes = sorted({bare(o) for o in contract.get("outcome") or []} & nodes)
    if not edges or not outcomes:
        ctx.skip("GRD-07")
        return
    adjust = {bare(a) for a in contract.get("adjust_for") or []}
    exposure = bare(contract["groups"]["column"]) \
        if (contract.get("groups") or {}).get("column") else None
    after = _closure(outcomes + ([exposure] if exposure else []), edges)
    bad = [finding("GRD-07", "after", column=c) for c in sorted(adjust & after)]
    if exposure in nodes:
        fixed = {bare(r["column"]) for r in (contract.get("population") or {}).get("include", [])
                 if r.get("op") == "eq"}
        backdoor = [(a, b) for a, b in edges if a != exposure]
        given = (adjust - after) | fixed
        ancestors = _closure([exposure], [(b, a) for a, b in edges])
        for outcome in outcomes:
            if outcome != exposure and _connected(exposure, outcome, given, backdoor):
                open_causes = sorted(
                    c for c in ancestors - given
                    if outcome in _closure([c], [(a, b) for a, b in edges if b != exposure]))
                bad += [finding("GRD-07", "missing", column=c) for c in open_causes[:2]]
    ctx.record("GRD-07", bad)


# ---------------------------------------------------------------- GRD-08: decision rule and design

def _decision_rule(ctx):
    rule = ctx.dictionary.get("decision_rule") or {}
    design = ctx.dictionary.get("design") or ""
    contract = ctx.contract
    test = contract.get("test")
    planned = _planned_analyses(design)
    if not test or (not rule and planned is None):
        ctx.skip("GRD-08")
        return
    bad = []
    scope = str(rule.get("scope") or "").lower()
    family = scope == "family" or "together" in scope
    if family and contract.get("n_tests", 0) > 1 and contract.get("correction", "none") == "none":
        bad.append(finding("GRD-08", "correction"))
    if (rule.get("alpha") is not None and test["alpha"] > rule["alpha"]) \
            or (rule.get("sides") is not None and test.get("sides") != rule["sides"]):
        bad.append(finding("GRD-08", "alpha"))
    stopping = (contract.get("stopping_rule") or {}).get("kind")
    if planned is not None and (contract.get("looks", 1) > planned or stopping == "until_significant"):
        bad.append(finding("GRD-08", "looks"))
    ctx.record("GRD-08", bad)
