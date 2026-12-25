"""Write `sim/planning_table.md` from `sim/calibrations-v1.json`.

python tools/planning_table.py            write the table
python tools/planning_table.py --check    compare only; exit code 1 on a difference
"""

import argparse
import json
import sys
from pathlib import Path

SIM = Path(__file__).resolve().parents[1] / "sim"
SOURCE = SIM / "calibrations-v1.json"
TARGET = SIM / "planning_table.md"

# Share and "nothing certified" as printed in BRIEF.md, step 5.
BRIEF = {"s1": (0.77, 0.00), "s2": (0.39, 0.13), "s3": (0.40, 0.05), "s4": (0.04, 0.83),
         "s5": (0.45, 0.29)}


def render(data: dict) -> str:
    if data["source"] != "sim":
        raise ValueError("the planning table takes simulated rows only")
    rows = {(r["scenario_id"], r["cutoff_mode"]): r for r in data["rows"]}
    runs = {r["runs"] for r in data["rows"]}
    if len(runs) != 1:
        raise ValueError("the scenarios have different numbers of runs")
    lines = [
        "<!-- Written by tools/planning_table.py. Do not edit. -->",
        "",
        f"Source: `sim`. {runs.pop():,} simulated calibrations per row, `delta = 0.05`, function "
        "`sim.calibrations.simulate`.",
        "",
        "|Accuracy, AUROC|Calibration tasks|X|Automated share|Best of the six cut-offs"
        "|Best of any threshold|Nothing certified|Brief: share, nothing|",
        "|---|---|---|---|---|---|---|---|",
    ]
    for scenario_id, (share, nothing) in BRIEF.items():
        r = rows[scenario_id, "golden"]
        lines.append(
            f"|{r['accuracy']:.2f}, {r['auroc']:.2f}|{r['n_tasks']}|{r['x']:.2f}"
            f"|{r['share_mean']:.3f}|{r['grid_best_share']:.2f}"
            f"|{r['any_threshold_best_share']:.2f}"
            f"|{r['n_nothing']:,} of {r['runs']:,} ({r['n_nothing'] / r['runs']:.3f})"
            f"|{share:.2f}, {nothing:.2f}|")
    lines += [
        "",
        "In every run the cut-offs come from 200 fresh scores without labels, as in the real "
        "procedure. The automated share is the mean over all runs; a run that certifies nothing "
        "counts as 0. The simulation estimates what to expect if scores are normal; the scores of "
        "the real model need not be.",
        "",
    ]
    return "\n".join(lines)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args(argv)
    text = render(json.loads(SOURCE.read_text(encoding="utf-8")))
    if args.check:
        same = TARGET.is_file() and TARGET.read_text(encoding="utf-8") == text
        print("unchanged" if same else f"{TARGET.name} differs: run tools/planning_table.py")
        return 0 if same else 1
    TARGET.write_text(text, encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
