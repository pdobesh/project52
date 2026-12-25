"""README table from a result file. Counts of runs, never a bare percentage."""

from collections import Counter

from .grid import LATENT, Cell, parse_cell
from .methods import METHODS
from .rule import BELOW, CONTROLS, REACHED, WITHIN_ERROR, held_k, in_range, status

COLUMNS = (
    "method", "scenario", "covered k of {n}", "false positives k of {n}", "power at +10, k of {n}",
    "power at +15, k of {n}", "mean width", "verdict in the stated range",
)


def verdicts(rows):
    """Verdict per method over all cells of its stated range in this file."""
    found = {method: Counter() for method in METHODS}
    for row in rows:
        if in_range(row["method"], parse_cell(row["cell_id"])):
            found[row["method"]][status(held_k(row), row["runs"])] += 1
    out = {}
    for method, seen in found.items():
        cells = sum(seen.values())
        if method in CONTROLS:
            word = "fails, as it must" if cells and seen[BELOW] == cells else "CONTROL PASSES"
            out[method] = f"{word}: below 0.93 in {seen[BELOW]} of {cells} cells"
        else:
            word = "FAILS" if seen[BELOW] or not cells else "holds"
            out[method] = f"{word}: reached 0.93 in {seen[REACHED]} of {cells} cells"
            if seen[WITHIN_ERROR]:
                out[method] += f", {seen[WITHIN_ERROR]} more within Monte Carlo error"
    return out


def markdown(rows, tasks=100, trials=3, rho_t=50, rho_i=0):
    """One scenario per pass rate; the verdict covers the whole stated range, not only this scenario."""
    by_key = {(row["cell_id"], row["method"]): row for row in rows}
    runs = {row["runs"] for row in rows}
    if len(runs) != 1:
        raise ValueError("the rows have different numbers of runs")
    n, words = f"{runs.pop():,}", verdicts(rows)

    def count(row, name):
        if name not in row:
            return "-"
        return f"{row[name]:,} (MC error {row[name[:-1] + 'mc_error_points']:.2f} points)"

    lines = ["| " + " | ".join(COLUMNS).format(n=n) + " |", "|" + "---|" * len(COLUMNS)]
    rates = sorted({parse_cell(row["cell_id"]).rate for row in rows})
    for method in METHODS:
        for rate in rates:
            cell = {d: Cell(LATENT, tasks, trials, rate, d, rho_t, rho_i) for d in (0, 10, 15)}
            row = {d: by_key.get((c.cell_id, method), {}) for d, c in cell.items()}
            if not row[0]:
                continue
            scenario = f"pass rate {rate / 100:.2f}"
            if not in_range(method, cell[0]):
                scenario += ", outside the stated range"
            lines.append("| " + " | ".join([
                method, scenario, count(row[0], "covered_k"), count(row[0], "false_positive_k"),
                count(row[10], "power_k"), count(row[15], "power_k"),
                f"{row[0]['mean_width']:.3f}" if "mean_width" in row[0] else "-", words[method],
            ]) + " |")
    lines += ["", f"Source: sim. {tasks} tasks, {trials} trials, rho_T {rho_t / 100}, rho_I {rho_i / 100}; "
              f"{n} runs per cell. Counts are runs; - means not applicable or not run in this grid."]
    return "\n".join(lines)
