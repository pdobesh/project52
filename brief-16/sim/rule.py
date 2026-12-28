"""What each method claims, where, and the check. Fixed before any cell of the study was simulated."""

import math
from collections import Counter

from evalstats import cp_bound

from .grid import LATENT, RUNS, cells_of, parse_cell
from .methods import INTERVALS, METHODS

MUST_REACH = 0.93
REACHED, WITHIN_ERROR, BELOW = "reached", "within_error", "below"


def _correlated(cell):
    return cell.model != LATENT or cell.rho_t + cell.rho_i >= 50


def _no_difference(cell):
    return cell.diff == 0


# method: (claims 0.95?, its stated range). README.md states the same ranges in words.
RANGES = {
    "clopper_pearson": (True, lambda c: True),
    "t_interval": (True, lambda c: c.rate < 85 or (c.rate == 85 and c.tasks >= 60)),  # narrowed post hoc, README
    "beta_binomial": (True, lambda c: c.rate >= 90),
    "mcnemar": (True, _no_difference),
    "paired_t": (True, _no_difference),
    "sign_flip": (True, _no_difference),
    "stopping_rule": (True, _no_difference),
    "wilson_pooled": (False, lambda c: c.trials > 1 and _correlated(c)),
    "mcnemar_every_task": (False, lambda c: c.diff == 0 and c.tasks >= 100 and c.rate <= 60),
}
CONTROLS = tuple(name for name, (claims, _) in RANGES.items() if not claims)


def in_range(method, cell):
    return RANGES[method][1](cell)


def held_k(row):
    """Runs in which the 0.95 statement held: covered, or no false positive."""
    if row["method"] in INTERVALS:
        return row["covered_k"]
    return row["runs"] - row["false_positive_k"]


def status(k, n):
    """`below` needs evidence beyond the Monte Carlo error, for a method and for a control alike."""
    if k >= MUST_REACH * n:
        return REACHED
    return BELOW if cp_bound(k, n, 0.95, "upper") < MUST_REACH else WITHIN_ERROR


def mc_error_points(k, n):
    """Monte Carlo standard error in points; (k+2)/(n+4) keeps it above 0 when k is 0 or n."""
    share = (k + 2) / (n + 4)
    return 100 * math.sqrt(share * (1 - share) / n)


def _row_problem(row, runs, judged):
    if row["runs"] != runs:
        return f"{row['runs']} runs instead of {runs}"
    counts = [value for name, value in row.items() if name.endswith("_k")]
    if not counts or any(type(k) is not int or not 0 <= k <= runs for k in counts):
        return "a count is missing or outside 0..runs"
    if judged and ("covered_k" if row["method"] in INTERVALS else "false_positive_k") not in row:
        return "the count that the claim is about is missing"
    return None


def check(rows, grid):
    """(errors, notes). Reads only counts; a status stored in a file is never trusted."""
    errors, notes, judged = [], [], Counter()
    expected = {(cell.cell_id, method) for cell in cells_of(grid) for method in METHODS}
    seen = Counter((row["cell_id"], row["method"]) for row in rows)
    for name, keys in (
        ("missing", expected - set(seen)),
        ("unexpected", set(seen) - expected),
        ("repeated", {key for key, times in seen.items() if times > 1}),
    ):
        if keys:
            errors.append(f"{len(keys)} {name} rows, first {min(keys)}")
    for row in rows:
        method, cell_id = row["method"], row["cell_id"]
        if (cell_id, method) not in expected:
            continue
        inside = in_range(method, parse_cell(cell_id))
        problem = _row_problem(row, RUNS[grid], inside)
        if problem:
            errors.append(f"{method} in {cell_id}: {problem}")
            continue
        if not inside:
            continue
        judged[method] += 1
        k, n = held_k(row), row["runs"]
        result = status(k, n)
        text = f"{method} in {cell_id}: held in {k} of {n} runs, limit {MUST_REACH * n:.0f}"
        if method in CONTROLS:
            if result != BELOW:
                errors.append(f"negative control passes: {text}")
        elif result == BELOW:
            errors.append(f"claim not met: {text}")
        elif result == WITHIN_ERROR:
            notes.append(f"below the limit, within Monte Carlo error: {text}")
    errors += [f"{method}: no cell in its stated range" for method in METHODS if not judged[method]]
    return errors, notes
