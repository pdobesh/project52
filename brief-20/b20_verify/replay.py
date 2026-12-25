"""RPL-01: the same tables, code and seeds must give the same result_vars."""
from .messages import finding


def _norm(value):
    if isinstance(value, float):
        return ("n", round(value, 6))
    if isinstance(value, int) and not isinstance(value, bool):
        return ("n", round(float(value), 6))
    return (type(value).__name__, value)


def check(ctx):
    run = ctx.launch("replay", 0)
    again = run["result_vars"] if run["exit_status"] == "ok" else None
    names = sorted(set(ctx.result_vars) | set(again or {}))
    differing = [n for n in names
                 if again is None or n not in again or n not in ctx.result_vars
                 or _norm(again[n]) != _norm(ctx.result_vars[n])]
    if differing:
        name = "answer" if "answer" in differing or again is None else differing[0]
        ctx.record("RPL-01", [finding("RPL-01", check="RPL", name=name)])
    else:
        ctx.record("RPL-01", [])
    ctx.replay_ok = not differing
