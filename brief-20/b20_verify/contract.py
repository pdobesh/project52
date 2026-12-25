"""CON checks: does the executed code stay within its declaration. No execution."""
from b20_exec import relations

from .messages import finding


def declared_columns(contract):
    """Bare names of every column the contract mentions."""
    refs = []
    population = contract.get("population") or {}
    refs += [rule["column"] for rule in population.get("include", [])]
    refs += population.get("dedupe_by", [])
    for field in ("unit_of_analysis", "outcome", "adjust_for"):
        refs += contract.get(field) or []
    if contract.get("cluster"):
        refs.append(contract["cluster"])
    if (contract.get("groups") or {}).get("column"):
        refs.append(contract["groups"]["column"])
    if contract.get("censoring"):
        refs.append(contract["censoring"]["flag"])
    refs += [s["column"] for s in contract.get("sentinels") or []]
    return {relations.split_ref(r)[1] for r in refs}


def _bare(ref):
    return relations.split_ref(ref)[1]


def check(ctx):
    contract, dictionary, facts, log = ctx.contract, ctx.dictionary, ctx.facts, ctx.run_log
    declared_tables = set(contract.get("tables") or [])
    read = {t["name"] for t in log.get("tables_read", [])}
    ctx.record("CON-01", [] if read == declared_tables else [finding("CON-01")])

    used = facts.used_columns()
    dictionary_columns = {c for _, c in relations.column_info(dictionary)}
    masks = facts.drop_masks()
    # Only row rules: the contract has no field for predictors, so a column that is merely read
    # (an exposure, a feature) cannot be asked to be declared.
    ruled = set().union(*masks) if masks else set()
    undeclared = (ruled & dictionary_columns) - declared_columns(contract)
    ctx.record("CON-02", [finding("CON-02", column=c) for c in sorted(undeclared)])

    required = list(contract.get("adjust_for") or []) + list(contract.get("outcome") or [])
    if (contract.get("groups") or {}).get("column"):
        required.append(contract["groups"]["column"])
    if contract.get("cluster"):
        required.append(contract["cluster"])
    missing = sorted({_bare(r) for r in required} - used)
    ctx.record("CON-03", [finding("CON-03", column=c) for c in missing])

    dropped = ruled if log.get("drops") else set()
    rules = [r["column"] for r in (contract.get("population") or {}).get("include", [])]
    rules += [s["column"] for s in contract.get("sentinels") or [] if s.get("action") == "drop_rows"]
    ctx.record("CON-04", [finding("CON-04", column=c)
                          for c in sorted({_bare(r) for r in rules} - dropped)])

    _rows(ctx)
    _tests(ctx)
    _units(ctx)


def _rows(ctx):
    base = (ctx.contract.get("population") or {}).get("table")
    log = ctx.run_log
    rows = [t["rows"] for t in log.get("tables_read", []) if t["name"] == base]
    if not rows:
        ctx.skip("CON-05")
        return
    drops = log.get("drops", [])
    if len(log.get("tables_read", [])) > 1 and any(d.get("table") is None for d in drops):
        ctx.skip("CON-05")  # a drop that cannot be assigned to a table
        return
    total = sum(d["rows_dropped"] for d in drops if d.get("table") in (None, base))
    used = ctx.result_vars.get("n_used")
    if used is None:
        ctx.record("CON-05", [finding("CON-05", "n_used")])
    else:
        ok = rows[0] - total == used
        ctx.record("CON-05", [] if ok else [finding("CON-05", a=rows[0], b=total, c=used)])


def _tests(ctx):
    contract, log = ctx.contract, ctx.run_log
    totals = log.get("totals", {})
    test = contract.get("test")
    n_tests, looks = contract.get("n_tests", 0), contract.get("looks", 1)
    allowed = n_tests * looks if test else 0
    pvalues = totals.get("pvalues", 0)
    ctx.record("CON-06", [] if pvalues <= allowed else [finding("CON-06", k=pvalues, n=allowed)])
    taken = totals.get("looks", 0)
    ctx.record("CON-07", [] if taken <= looks else [finding("CON-07", k=taken, n=looks)])

    claimed = ctx.result_vars.get("finding")
    p_values = [t["p_min"] for t in log.get("tests", []) if t.get("p_min") is not None]
    if claimed is None or not test or not p_values:
        ctx.skip("CON-08")
        return
    p_min, alpha = min(p_values), test["alpha"]
    correction = contract.get("correction", "none")
    if correction == "benjamini_hochberg":
        if claimed and p_min > alpha:
            ctx.record("CON-08", [finding("CON-08")])
        elif claimed:
            ctx.record("CON-08", [])
        else:
            ctx.skip("CON-08")
        return
    if correction in ("bonferroni", "holm"):
        alpha = alpha / max(1, n_tests * looks)
    ctx.record("CON-08", [] if bool(claimed) == (p_min <= alpha) else [finding("CON-08")])


# (unit of a column, unit of the answer) -> factor from the first to the second
UNIT_FACTORS = {
    ("tenth", "points"): 0.1, ("0.1 degc", "degc"): 0.1, ("cn·m", "n·m"): 0.01,
    ("s", "min"): 1 / 60, ("min", "h"): 1 / 60, ("h", "days"): 1 / 24, ("g", "kg"): 0.001,
}


def _factors(dictionary, ref, unit, target):
    out = []
    for entry in dictionary.get("conversions", []) or []:
        if relations.find_column(dictionary, entry["column"]) != ref:
            continue
        if entry.get("unit_column"):
            sizes = {str(k).lower(): v for k, v in entry["units"].items()}
            if target in sizes:
                return [sizes[k] / sizes[target] for k in sizes if k != target]
        elif str(entry.get("to", "")).strip().lower() == target and unit != target:
            return [entry["factor"]]
    if unit == "dozen" and target != "dozen":
        return [12]
    if unit == "min" and target.endswith("per hour"):
        return [60]
    return [UNIT_FACTORS[(unit, target)]] if (unit, target) in UNIT_FACTORS else []


def _units(ctx):
    target = str(ctx.contract.get("unit") or "").strip().lower()
    info = relations.column_info(ctx.dictionary)
    numbers = ctx.facts.numbers()
    used = ctx.facts.used_columns()
    applicable, bad = False, []
    for ref in sorted(info):
        if ref[1] not in used or not target:
            continue
        unit = str(info[ref].get("unit") or "").strip().lower()
        factors = _factors(ctx.dictionary, ref, unit, target)
        if not factors:
            continue
        applicable = True
        for factor in factors:
            if not any(abs(n - f) <= 1e-4 * abs(f) for n in numbers for f in (factor, 1 / factor)):
                bad.append(finding("CON-09", column=ref[1]))
                break
    if applicable:
        ctx.record("CON-09", bad)
    else:
        ctx.skip("CON-09")
