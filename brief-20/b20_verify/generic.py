"""Weak baseline, reported apart and never part of the verdict: shuffled rows, renamed columns."""
from b20_exec import relations

from .messages import finding


def _same(a, b, relative):
    if set(a) != set(b):
        return False
    for name, value in a.items():
        other = b[name]
        if isinstance(value, (bool, str)) or isinstance(other, (bool, str)):
            if value != other or type(value) is not type(other):
                return False
        elif abs(value - other) > relative * max(abs(value), abs(other)) + 1e-12:
            return False
    return True


def check(ctx):
    """Returns (verdict, findings, statuses)."""
    findings, statuses = [], {}
    for relation, code in (("shuffle_rows", "GEN-SHUF"), ("rename_columns", "GEN-REN")):
        if relation == "shuffle_rows" and ctx.contract.get("operation") == "test_sequential" \
                or relations.uses_random(ctx.code):
            statuses[code] = "not_applicable"
            continue
        run = ctx.launch(relation, 0, counted=False)
        if run["relation_info"] and not run["relation_info"].get("applicable", True):
            statuses[code] = "not_applicable"
        elif run["exit_status"] == "ok" and _same(
                ctx.result_vars, run["result_vars"], ctx.config["tolerance"]["relative_generic"]):
            statuses[code] = "pass"
        else:
            statuses[code] = "block"
            findings.append(finding(code, check="GEN"))
    return ("block" if findings else "pass"), findings, statuses
