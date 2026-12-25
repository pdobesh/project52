"""Re-analysis of real results: the table "Real sets" as Markdown.

    PYTHONPATH=brief-16 python brief-16/analysis/reanalysis.py [brief-16/fixtures/real/]
"""

import argparse
import math
from pathlib import Path

from evalstats import cp_interval, design_effect, detectable_difference, task_outcomes, wilson_interval
from evalstats.report import discordant, load_sets, task_passes

REAL = Path(__file__).resolve().parents[1] / "fixtures" / "real"
COLUMNS = (
    "Configuration",
    "Passed k of n tasks",
    "95% interval (cp_interval)",
    "Design effect",
    "Detectable difference, points",
    "WRONG METHOD: pooled trials (wilson_interval)",
)


def analyse(meta, rows):
    """One dict per arm, the baseline first."""
    outcomes, passes = task_outcomes(rows), task_passes(rows)
    baseline = meta["baseline_arm"]
    found = []
    for arm in [baseline, *sorted(set(outcomes) - {baseline})]:
        trials = [outcomes[arm][task] for task in sorted(outcomes[arm])]
        n, k = len(trials), sum(passes[arm].values())
        pooled_k, pooled_n = sum(map(sum, trials)), sum(map(len, trials))
        differ = None if arm == baseline else sum(discordant(passes, baseline, arm))
        found.append({
            "title": meta["title"],
            "arm": arm,
            "source": rows[0]["source"],
            "k": k,
            "n": n,
            "interval": cp_interval(k, n),
            "design_effect": None if pooled_n == n else design_effect(trials),
            "differ": differ,
            "detectable": detectable_difference(n, differ / n) if differ else None,
            "pooled_k": pooled_k,
            "pooled_n": pooled_n,
            "pooled_interval": wilson_interval(pooled_k, pooled_n),
        })
    return found


def span(interval):
    return f"{interval[0]:.2f} to {interval[1]:.2f}"


def cells(item):
    if item["design_effect"] is None:
        effect = "one trial per task"
    elif math.isnan(item["design_effect"]):
        effect = "cannot be estimated"
    else:
        effect = f"{item['design_effect']:.2f}"
    if item["differ"] is None:
        detectable = "baseline"
    else:
        size = "none" if item["detectable"] is None else f"{item['detectable']:.1f}"
        detectable = f"{size} (tasks that differ from the baseline: {item['differ']} of {item['n']})"
    if item["pooled_n"] == item["n"]:
        pooled = "one trial per task"
    else:
        pooled = f"{item['pooled_k']} of {item['pooled_n']}, {span(item['pooled_interval'])}"
    return (
        f"{item['title']}, {item['arm']}",
        f"{item['k']} of {item['n']}",
        span(item["interval"]),
        effect,
        detectable,
        pooled,
    )


NOTES = (
    "Source: real. The unit is the task; a task passes when more than half of its trials are correct.",
    "Detectable difference: detectable_difference, exact McNemar, two-sided 0.05, power 0.80, at the observed "
    "share of tasks that differ from the baseline. It is computed after the fact, not planned.",
    "The last column treats trials of one task as independent. It is shown only as the wrong method.",
    "A difference below the detectable difference is not interpreted.",
)


def table(folder=REAL):
    lines = ["|" + "|".join(COLUMNS) + "|", "|" + "---|" * len(COLUMNS)]
    for meta, rows in load_sets(folder):
        lines += ["|" + "|".join(cells(item)) + "|" for item in analyse(meta, rows)]
    return "\n".join(["Real sets", "", *lines, "", "\n\n".join(NOTES)])


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("folder", type=Path, nargs="?", default=REAL)
    print(table(parser.parse_args().folder))


if __name__ == "__main__":
    main()
