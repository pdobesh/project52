"""Run every scenario and write `sim/calibrations-v1.json`.

python -m sim.run            simulate and write the file
python -m sim.run --check    simulate and compare with the file; exit code 1 on a difference
"""

import argparse
import json
import sys
import time
from pathlib import Path

from sim import exact
from sim import scenarios as sc
from sim.calibrations import any_threshold_best_share, grid_best_share, simulate

OUTPUT = Path(__file__).with_name("calibrations-v1.json")


def build(log=lambda text: None) -> dict:
    rows = []
    for scenario in (*sc.SCENARIOS, exact.boundary_scenario()):
        for mode in scenario.modes:
            start = time.perf_counter()
            row = {
                "scenario_id": scenario.scenario_id,
                "cutoff_mode": mode,
                "accuracy": round(scenario.accuracy, 6),
                "auroc": scenario.auroc,
                "n_tasks": scenario.n_tasks,
                "x": scenario.x,
                "delta": sc.DELTA,
                **simulate(scenario, mode),
                "grid_best_share": grid_best_share(scenario.accuracy, scenario.auroc, scenario.x),
                "any_threshold_best_share": round(
                    any_threshold_best_share(scenario.accuracy, scenario.auroc, scenario.x), 6),
            }
            if mode == "fixed":
                row["nothing_exact"] = round(exact.nothing_certified(scenario), 6)
            rows.append(row)
            log(f"{scenario.scenario_id} {mode}: {time.perf_counter() - start:.2f} s")
    return {"schema": "b18-sim-calibrations/v1", "source": "sim", "seed_root": sc.ROOT_SEED,
            "block": sc.BLOCK, "n_golden": sc.N_GOLDEN, "n_holdout": sc.N_HOLDOUT, "rows": rows}


def dump(data: dict) -> str:
    return json.dumps(data, indent=1, sort_keys=True) + "\n"


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args(argv)
    start = time.perf_counter()
    text = dump(build(log=print))
    print(f"total: {time.perf_counter() - start:.1f} s")
    if args.check:
        same = OUTPUT.is_file() and OUTPUT.read_text(encoding="utf-8") == text
        print("unchanged" if same else f"{OUTPUT.name} differs: run python -m sim.run")
        return 0 if same else 1
    OUTPUT.write_text(text, encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
