"""BND checks: what goes out is what the executed code produced."""
import hashlib

from .messages import finding


def _rounded(value, decimals):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return value
    return round(float(value), decimals)


def contract_sha256(contract):
    """Hash by the shared canonical form (step 10); None while that module is absent."""
    try:
        from b20_exec.contract import canonical_bytes
    except ImportError:
        return None
    return hashlib.sha256(canonical_bytes(contract)).hexdigest()


def check(ctx):
    decimals = ctx.answer_spec.get("decimals", 6)
    delivered = ctx.delivered
    bad = []
    names = ["answer"] + (["finding"] if ctx.answer_spec.get("needs_finding")
                          or delivered.get("finding") is not None else [])
    for name in names:
        value, executed = delivered.get(name), ctx.result_vars.get(name)
        same = (value is not None and executed is not None
                and isinstance(value, bool) == isinstance(executed, bool)
                and _rounded(value, decimals) == _rounded(executed, decimals))
        if not same:
            bad.append(finding("BND-01", name=name))
    ctx.record("BND-01", bad)

    entries = [_rounded(v, decimals) for v in ctx.result_vars.values()
               if isinstance(v, (int, float)) and not isinstance(v, bool)]
    loose = [n for n in delivered.get("other_numbers") or [] if _rounded(n, decimals) not in entries]
    ctx.record("BND-02", [finding("BND-02")] if loose else [])
    ctx.record("BND-03", [finding("BND-03")] if ctx.facts.constant_answer() else [])

    bad = []
    if hashlib.sha256(ctx.code.encode("utf-8")).hexdigest() != ctx.code_sha256:
        bad.append(finding("BND-04"))
    computed = contract_sha256(ctx.contract)
    if computed is not None and computed != ctx.contract_sha256:
        bad.append(finding("BND-04", "contract"))
    ctx.record("BND-04", bad)
