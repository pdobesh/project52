"""REL checks: the program is run again on changed tables and the answers are related."""
from b20_exec import relations

from .messages import EXPECTED, finding

CODES = {"dup_rows": "REL-DUP", "unit_scale": "REL-UNIT", "swap_labels": "REL-SWAP",
         "permute_outcome": "REL-PERM", "add_outside_population": "REL-POP"}
FINDING_KEPT = {"unit_scale", "swap_labels", "add_outside_population"}


def applicable(ctx, relation):
    rule = ctx.config["relations"].get(ctx.contract.get("operation"), {}).get(relation)
    if rule is None:
        return False
    if relation != "permute_outcome" and relations.uses_random(ctx.code):
        return False
    if not relations.plan_relation(relation, ctx.contract, ctx.dictionary, ctx.code)["applicable"]:
        return False
    if relation == "permute_outcome" and rule == "no_finding":
        return ctx.contract.get("test") is not None and ctx.result_vars.get("finding") is not None
    if relation == "dup_rows" and ctx.may_be_width():
        return relations.cluster_ref(ctx.dictionary) is not None
    return True


def _tolerance(ctx, relation, expected, k):
    tol = ctx.config["tolerance"]
    statistic = (ctx.contract.get("measure") or {}).get("statistic")
    if statistic == "count":
        return 0.0
    relative = tol["relative_time_to_event"] \
        if ctx.contract.get("operation") == "time_to_event" else tol["relative"]
    if relation == "dup_rows" and ctx.is_width() and "MixedLM" in ctx.code:
        relative = tol["relative_mixed_model_width"]
    rounding = (1 + k) * 0.5 * 10.0 ** -ctx.answer_spec.get("decimals", 6)
    return max(relative * abs(expected), rounding)


def violation(ctx, relation, run):
    """Name of the broken expectation, or None."""
    rule = ctx.config["relations"][ctx.contract["operation"]][relation]
    a, b = ctx.result_vars.get("answer"), run["result_vars"].get("answer")
    claim, claim_after = ctx.result_vars.get("finding"), run["result_vars"].get("finding")
    if relation == "permute_outcome" and rule == "no_finding":
        return "no_finding" if claim_after is not False else None
    if a is None or b is None:
        return "same"
    measure = ctx.contract.get("measure") or {}
    contrast, k, name = measure.get("contrast"), 1, rule
    if rule == "changes":
        floor = max(ctx.config["tolerance"]["change_min_relative"] * abs(a),
                    10.0 ** -ctx.answer_spec.get("decimals", 6))
        return None if abs(b - a) > floor else "changes"
    expected = a
    if rule == "same_or_double":
        doubles = measure.get("statistic") in ("count", "sum") and contrast != "ratio" \
            and not ctx.is_width()
        expected, k, name = (2 * a, 2, "double") if doubles else (a, 1, "same")
    elif rule == "scale":
        info = run.get("relation_info") \
            or relations.plan_relation("unit_scale", ctx.contract, ctx.dictionary)
        k = 1 if info.get("mode") == "reexpress" else info.get("answer_factor", 1)
        expected, name = k * a, "scale" if k != 1 else "same"
    elif rule in ("swap", "negate"):
        if ctx.may_be_width() and not ctx.is_width() and abs(b - a) <= _tolerance(ctx, relation, a, k):
            expected, name = a, "same"
        elif ctx.is_width():
            name = "same"
        elif rule == "swap" and contrast == "ratio":
            expected, name = (1 / a if a else a), "invert"
        else:
            expected, name = -a, "negate"
    elif rule == "magnitude":
        a, b, expected = abs(a), abs(b), abs(a)
    if rule == "near":
        limit = ctx.config["tolerance"]["absolute_score_holdout"]
    else:
        limit = _tolerance(ctx, relation, expected, k)
    if abs(b - expected) > limit + 1e-12:
        return name
    if relation in FINDING_KEPT and claim is not None and claim_after != claim:
        return "finding"
    return None


def one_run(ctx, relation, index):
    """('pass'|'block'|'not_applicable', finding or None)."""
    run = ctx.launch(relation, index)
    if run["relation_info"] and not run["relation_info"].get("applicable", True):
        return "not_applicable", None
    code = CODES[relation]
    if run["exit_status"] != "ok":
        return "block", finding("REL-ERR", check="REL", relation=relation)
    broken = violation(ctx, relation, run)
    if broken is None:
        return "pass", None
    values = {"expected": EXPECTED[broken]}
    if relation == "swap_labels":
        column = (ctx.contract.get("groups") or {}).get("column")
        values["column"] = relations.split_ref(column)[1] if column else "the compared versions"
    return "block", finding(code, check="REL", **values)


def check(ctx):
    order = ["permute_outcome", "add_outside_population", "unit_scale", "dup_rows"]
    again = False
    for relation in order:
        code = CODES[relation]
        if not applicable(ctx, relation):
            ctx.skip(code)
        elif not ctx.budget_left():
            ctx.checks[code] = "not_run"
        else:
            status, found = one_run(ctx, relation, 0)
            # A single violation of a shuffle can be chance: it blocks only if a second agrees.
            if relation == "permute_outcome" and status == "block" and found["code"] == code:
                again, first = True, found
                continue
            _store(ctx, code, status, found)
    if again:
        status, found = one_run(ctx, "permute_outcome", 1) if ctx.budget_left() \
            else ("not_run", None)
        if status == "block":
            _store(ctx, "REL-PERM", "block", found if found["code"] == "REL-ERR" else first)
        else:
            _store(ctx, "REL-PERM", "pass" if status == "pass" else "not_run", None)
    if not applicable(ctx, "swap_labels"):
        ctx.skip("REL-SWAP")
    elif again or not ctx.budget_left():
        ctx.checks["REL-SWAP"] = "not_run"
    else:
        _store(ctx, "REL-SWAP", *one_run(ctx, "swap_labels", 0))


def _store(ctx, code, status, found):
    ctx.checks[code] = status
    if found:
        ctx.findings.append(found)
