"""Build the frozen set evalruns-v1: simulated outcomes of two configurations in six scenarios.

    python -m labsim.build_evalruns --out <folder> --generator-commit <40 hex> --frozen-at <UTC, Z>
    python -m labsim.build_evalruns --check      # rebuild in a temporary folder, compare the bytes

Run it in WSL or on Linux. The seed and every parameter were fixed before the first draw; no scenario was
drawn again because of how its outcomes looked.
"""

import argparse
import json
import sys
import tempfile
from pathlib import Path

import yaml

from labsim import core, evalruns

TASKSET_ID = "evalruns-v1"
SEED = 20270101
TASKS = 200
TRIALS = 3
ARMS = ("A", "B")
# A fixed synthetic time: a simulated outcome did not occur at any real time.
OCCURRED_AT = "2026-12-24T00:00:00Z"
FROZEN = Path(__file__).resolve().parents[1] / "fixtures" / "labsim" / "v1" / TASKSET_ID

LATENT = {"model": "latent_normal", "parameters": {"rho_t": 0.5, "rho_i": 0.0}}
# The file name is the neutral key; only dgp.yaml says what a scenario holds.
SCENARIOS = {
    "s01": {"purpose": "equal configurations", "pass_rates": [0.60, 0.60], **LATENT},
    "s02": {"purpose": "design point, gain of 15 points", "pass_rates": [0.60, 0.75], **LATENT},
    "s03": {"purpose": "gain of 10 points", "pass_rates": [0.60, 0.70], **LATENT},
    "s04": {"purpose": "equal configurations, high pass rate", "pass_rates": [0.95, 0.95], **LATENT},
    "s05": {
        "purpose": "gain of 15 points, logistic-normal model",
        "pass_rates": [0.60, 0.75],
        "model": "logistic_normal",
        "parameters": {"sigma_t": 1.8, "sigma_i": 0.0},
    },
    "s06": {
        "purpose": "gain of 15 points, mix with tasks that always pass or always fail",
        "pass_rates": [0.60, 0.75],
        "model": "mixture",
        "parameters": {"always_pass": 0.2, "always_fail": 0.05, "rho_t": 0.5, "rho_i": 0.0},
    },
}
SIMULATORS = {
    "latent_normal": evalruns.simulate,
    "logistic_normal": evalruns.simulate_logistic_normal,
    "mixture": evalruns.simulate_mixture,
}


def dgp():
    return {
        "taskset_id": TASKSET_ID,
        "family": "evalruns",
        "seed": SEED,
        "synthetic": True,
        "arms": list(ARMS),
        "tasks_per_scenario": TASKS,
        "trials_per_task": TRIALS,
        "models": {
            "latent_normal": "pass if z(p_c) + sqrt(rho_t) u_i + sqrt(rho_i) w_ci"
            " + sqrt(1 - rho_t - rho_i) e_cit > 0; u, w, e standard normal",
            "logistic_normal": "P(pass) = expit(a_c + sigma_t u_i + sigma_i w_ci); a_c is solved so that"
            " the marginal pass rate is p_c",
            "mixture": "a task passes always with probability always_pass and fails always with probability"
            " always_fail, for both arms; the other tasks follow latent_normal at the rate"
            " (p_c - always_pass) / (1 - always_pass - always_fail)",
        },
        "scenarios": SCENARIOS,
        "notes": [
            "pass_rates are the marginal rates over the task population, in the order of arms;"
            " the drawn tasks give other shares",
            "every scenario has its own tasks; scenarios are never pooled",
            "the order of the tasks in tasks.ndjson is the order in which a sequential analysis reads them",
            "no scenario is fitted to an earlier brief",
            "in the result rows taskset_sha256 is null, because that hash covers the rows themselves",
        ],
    }


def _result_rows(number, key):
    scenario = SCENARIOS[key]
    rng = core.rng_for(SEED, "evalruns", TASKSET_ID, "outcomes", number)
    passed = SIMULATORS[scenario["model"]](
        rng, 1, TASKS, TRIALS, scenario["pass_rates"], **scenario["parameters"]
    )[0]
    stamp = OCCURRED_AT.replace("-", "").replace(":", "")
    suffix = f"{core.seed_for(SEED, 'evalruns', TASKSET_ID, 'run', str(number)):016x}"[:8]
    for i in range(TASKS):
        for a, arm in enumerate(ARMS):
            for t in range(TRIALS):
                ok = bool(passed[a, i, t])
                yield {
                    "run_id": f"b16-{stamp}-{suffix}",
                    "suite_id": f"{TASKSET_ID}-{key}",
                    "task_id": core.task_id(TASKSET_ID, number * TASKS + i),
                    "arm": arm,
                    "source": "sim",
                    "taskset_sha256": None,
                    "plan_sha256": None,
                    "config_hash": None,
                    "trial_no": t + 1,
                    "outcome": "correct" if ok else "wrong",
                    "is_correct": ok,
                    "violation": False,
                    "synthetic": True,
                    "input_tokens": 0,
                    "output_tokens": 0,
                    "cost_usd": "0.000000",
                    "latency_ms": None,
                    "occurred_at": OCCURRED_AT,
                }


def build(folder, *, generator_commit, frozen_at):
    """Write the task set into a new or empty folder and return its manifest."""
    folder = Path(folder)
    if folder.exists() and any(folder.iterdir()):
        raise FileExistsError("the output folder is not empty; a frozen set is never overwritten")
    (folder / "data").mkdir(parents=True)
    # The JSON round trip drops shared objects, which YAML would write as aliases.
    text = yaml.safe_dump(json.loads(json.dumps(dgp())), sort_keys=True, allow_unicode=True, width=100)
    (folder / "dgp.yaml").write_bytes(text.encode())
    tasks = [
        {"task_id": core.task_id(TASKSET_ID, number * TASKS + i), "split": key}
        for number, key in enumerate(SCENARIOS)
        for i in range(TASKS)
    ]
    core.write_ndjson(folder / "tasks.ndjson", tasks)
    for number, key in enumerate(SCENARIOS):
        core.write_ndjson(folder / "data" / f"{key}.ndjson", _result_rows(number, key))
    return core.write_manifest(
        folder,
        taskset_id=TASKSET_ID,
        family="evalruns",
        seed=SEED,
        splits={key: TASKS for key in SCENARIOS},
        generator_commit=generator_commit,
        frozen_at=frozen_at,
    )


def differences(frozen=FROZEN):
    """Rebuild and return the files that differ from the frozen set; an empty list means equal bytes."""
    frozen = Path(frozen)
    manifest = json.loads((frozen / core.MANIFEST).read_text(encoding="utf-8"))
    with tempfile.TemporaryDirectory() as tmp:
        new = Path(tmp) / TASKSET_ID
        build(new, generator_commit=manifest["generator_commit"], frozen_at=manifest["frozen_at"])
        names = {p.relative_to(root).as_posix() for root in (frozen, new) for p in root.rglob("*") if p.is_file()}
        return sorted(
            name
            for name in names
            if not (frozen / name).is_file()
            or not (new / name).is_file()
            or (frozen / name).read_bytes() != (new / name).read_bytes()
        )


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true", help="compare a rebuild with the frozen set")
    parser.add_argument("--out", type=Path)
    parser.add_argument("--generator-commit")
    parser.add_argument("--frozen-at")
    args = parser.parse_args(argv)
    if args.check:
        changed = differences()
        print("differs: " + ", ".join(changed) if changed else "evalruns-v1: the rebuild gives the same bytes")
        return 1 if changed else 0
    if not (args.out and args.generator_commit and args.frozen_at):
        parser.error("give --check, or --out, --generator-commit and --frozen-at")
    manifest = build(args.out, generator_commit=args.generator_commit, frozen_at=args.frozen_at)
    print(f"{TASKSET_ID} {manifest['taskset_sha256']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
