"""Write the tables of README.md from the committed result files.

python tools/readme_tables.py            rewrite the blocks between the markers
python tools/readme_tables.py --check    compare only; exit code 1 on a difference

A block is `<!-- BEGIN table:NAME -->` to `<!-- END table:NAME -->`. No number in a block is typed by
hand. A result that does not exist is printed as "Not run", never left out.
"""

import argparse
import json
import re
import sys
from decimal import Decimal
from pathlib import Path

BRIEF = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BRIEF))

NOTHING = "nothing certified, escalate everything"
CERTIFICATE = "results/certificate-v1.json"
HOLDOUT = "results/holdout-score-v1.json"
DRILL = "results/detail/b18-drill.json"
REPORT = "results/detail/calibration-report-v1.json"
BUDGET = "results/detail/b18-budget.json"  # proposal: {"calls": n, "read_at": "...Z"}
SIMULATION = "sim/calibrations-v1.json"
PLANNING = "sim/planning_table.md"
CLAIMS = "validation/claims.yaml"
LIVE = ("results/b18-smoke.ndjson", "results/b18-llm-samples.ndjson")
BLOCK = re.compile(r"(<!-- BEGIN table:([a-z-]+) -->\n)(.*?)(<!-- END table:\2 -->)", re.DOTALL)


def not_run(path: str) -> str:
    return f"**Not run.** `brief-18/{path}` does not exist yet.\n"


def load(root: Path, path: str):
    file = root / path
    return json.loads(file.read_text(encoding="utf-8")) if file.is_file() else None


def table(header, rows) -> str:
    lines = ["|" + "|".join(header) + "|", "|" + "---|" * len(header)]
    return "\n".join(lines + ["|" + "|".join(str(cell) for cell in row) + "|" for row in rows]) + "\n"


def of(k: int, m: int) -> str:
    return f"{k:,} of {m:,}"


def bound(value) -> str:
    return "none" if value is None else f"{value:.4f}"


def cut(value) -> str:
    return "none" if value is None else f"{value:.6f}" if isinstance(value, float) else str(value)


# --- simulation --------------------------------------------------------------------------------

def planning(root: Path) -> str:
    file = root / PLANNING
    if not file.is_file():
        return not_run(PLANNING)
    lines = file.read_text(encoding="utf-8").splitlines()
    return "\n".join(line for line in lines if not line.startswith("<!--")).strip("\n") + "\n"


def simulation(root: Path) -> str:
    data = load(root, SIMULATION)
    if data is None:
        return not_run(SIMULATION)
    if data["source"] != "sim":
        raise ValueError("the simulation table takes simulated rows only")
    from b18_certify.stats import cp_interval

    def share(k, n):
        low, high = cp_interval(k, n)
        return f"{of(k, n)} ({low:.4f} to {high:.4f})"

    rows = [
        (f"{r['accuracy']:.2f}, {r['auroc']:.2f}", r["n_tasks"], f"{r['x']:.2f}", r["cutoff_mode"],
         share(r["n_violation"], r["runs"]), share(r["n_naive_violation"], r["runs"]),
         of(r["n_nothing"], r["runs"]))
        for r in data["rows"]
    ]
    return (
        "Source: `sim`. Function `sim.calibrations.simulate`, intervals `cp_interval`, 95%. A run breaks the "
        "target when the true error rate of its chosen cut-off is above X; the procedure may do so in at most "
        "0.05 of runs. `golden`: the cut-offs come from 200 fresh scores in every run, as in the real "
        "procedure. `fixed`: they are the exact quantiles.\n\n"
        + table(("Accuracy, AUROC", "Tasks", "X", "Cut-offs", "Procedure breaks the target",
                 "Naive tuning breaks the target", "Nothing certified"), rows))


# --- certificate -------------------------------------------------------------------------------

def _legs(certificate) -> dict:
    return {leg["leg"]: leg for leg in certificate["legs"]}


def _chosen_cells(chosen, n):
    if chosen is None:
        return [NOTHING, of(0, n), "none", "none"]
    return [cut(chosen["cutoff"]), of(chosen["m"], n), of(chosen["k"], chosen["m"]), bound(chosen["upper"])]


def _holdout_cell(holdout) -> str:
    if holdout is None:
        return "not run"
    policy = holdout["policy"]
    if not policy["automated_m"]:
        return "none automated"
    return (f"{of(policy['errors_k'], policy['automated_m'])} "
            f"({bound(policy['lower_bound'])}, {bound(policy['upper_bound'])})")


def certificate(root: Path) -> str:
    data = load(root, CERTIFICATE)
    if data is None:
        return not_run(CERTIFICATE)
    holdout = load(root, HOLDOUT)
    if holdout is not None and holdout["policy_sha256"] != data["policy_sha256"]:
        raise ValueError("the holdout score and the certificate belong to different policies")
    legs = _legs(data)
    model = legs["model"]
    naive = model["naive"]
    rows = [["model", model["n_tasks"], f"{data['x']:.2f}, {data['delta']:.2f}",
             *_chosen_cells(model["chosen"], model["n_tasks"]), _holdout_cell(holdout),
             f"{cut(naive['cutoff'])}: {of(naive['k'], naive['m'])}" if naive else "none"]]
    if "llm" in legs:
        llm_leg = legs["llm"]
        if llm_leg["status"] != "description":
            raise ValueError("the LLM leg is not marked as description")
        rows.append(["Nova Lite (description)", llm_leg["n_tasks"], f"{data['x']:.2f}, {data['delta']:.2f}",
                     *_chosen_cells(llm_leg["chosen"], llm_leg["n_tasks"]), "no holdout", "not computed"])
    else:
        rows.append(["Nova Lite (description)", "not run", *["-"] * 7])
    text = (
        f"Source: `{data['source']}`. Function `b18_certify.procedure.certify`, bounds `cp_bound`, exact, one-sided, "
        "95%. `policy_sha256` " f"`{data['policy_sha256'][:16]}`, `plan_sha256` `{data['plan_sha256'][:16]}`.\n\n")
    if data["source"] == "sim":
        text += "**A stand-in model, not a result of Brief 18.**\n\n"
    text += table(
        ("Leg", "Calibration tasks", "X, delta", "Cut-off chosen", "Automated m of n", "Errors k of m",
         "Exact upper bound", "Holdout errors k of m (lower, upper bound)", "Naive tuning would choose"), rows)
    return text + (
        "\nCertified is \"the error rate is at most X\". The printed upper bound belongs to the chosen cut-off "
        "alone and is not adjusted for the choice.\n")


def steps(root: Path) -> str:
    data = load(root, CERTIFICATE)
    if data is None:
        return not_run(CERTIFICATE)
    model = _legs(data)["model"]
    rows = []
    for step in model["steps"]:
        state = "accepted" if step["accepted"] else "failed, stop" if step["tested"] else "not tested"
        p = "-" if step["p"] is None else f"{step['p']:.6f}"
        rows.append((cut(step["cutoff"]), of(step["m"], model["n_tasks"]), of(step["k"], step["m"]), p, state))
    return (f"Source: `{data['source']}`. Function `b18_certify.procedure.certify`.\n\n"
            + table(("Cut-off, strict to loose", "Automated", "Errors", "p", "Result"), rows))


def baseline(root: Path) -> str:
    data = load(root, CERTIFICATE)
    if data is None:
        return not_run(CERTIFICATE)
    model = _legs(data)["model"]
    n, chosen, draw = model["n_tasks"], model["chosen"], model["random_deferral"]

    def row(name, entry):
        return (name, of(entry["m"], n), of(entry["k"], entry["m"]),
                f"{bound(entry['low'])} to {bound(entry['high'])}")

    from b18_certify.stats import cp_interval

    if chosen:
        low, high = cp_interval(chosen["k"], chosen["m"])
        rows = [row("policy", chosen | {"low": low, "high": high})]
    else:
        rows = [("policy", of(0, n), "none", "none")]
    rows += [row(f"{entry['arm']}, automate all it answers", entry) for entry in model["baselines"]]
    rows.append(row("model, automate all", model["automate_all"]))
    text = ""
    if draw:
        rows.append(row("random deferral, one seeded draw", draw))
        text = (f"\nRandom deferral of the same size makes {draw['mean_k']:.1f} errors on average; 95% of the "
                f"draws lie between {draw['low_k']} and {draw['high_k']} (exact, hypergeometric).\n")
    return (f"Source: `{data['source']}`. The same {n} tasks for every arm. Intervals `cp_interval`, 95%. "
            "Description: no test between the arms.\n\n"
            + table(("Arm", "Automated", "Errors", "95% interval"), rows) + text)


def llm(root: Path) -> str:
    data = load(root, CERTIFICATE)
    if data is None:
        return not_run(CERTIFICATE)
    leg = _legs(data).get("llm")
    if leg is None:
        return not_run(LIVE[1])
    splits = {"calibration": (leg, leg["steps"]), "test": (leg["test"], leg["test"]["cutoffs"])}
    rows = [(split, f"at least {step['cutoff']}", of(step["m"], part["n_tasks"]), of(step["k"], step["m"]),
             bound(step["upper"]))
            for split, (part, steps_) in splits.items() for step in steps_]
    text = (f"Source: `{data['source']}`. Function `b18_certify.llm.llm_leg`, bounds `cp_bound`. The unit is the "
            "task: a task is wrong when any of its four samples is wrong. **Description.** The procedure runs on "
            "`calibration` only.\n\n"
            + table(("Split", "Samples that agree with the first", "Tasks", "Errors", "Exact upper bound"), rows)
            + f"\n{leg['statement']}\n")
    for split, (part, _) in splits.items():
        arms = "; ".join(f"`{arm['arm']}` {of(arm['k'], arm['m'])} ({bound(arm['low'])} to {bound(arm['high'])})"
                         for arm in part["baselines"]) or "not run"
        text += (f"\nSplit `{split}`: errors without a model, automate all (`cp_interval`, 95%): {arms}. Unreadable "
                 f"samples: {of(part['unreadable_samples'], part['samples'])}.\n")
    return text + f"\nSamples missing because the call cap was reached: {leg['missing_samples']}.\n"


def holdout(root: Path) -> str:
    score = load(root, HOLDOUT)
    if score is None:
        return not_run(HOLDOUT)
    from holdout.reading import problems, sentence

    found = problems(score)
    if found:
        raise ValueError("; ".join(found))
    model = score["model"]
    return (f"Source: `{score['source']}`. Function `holdout.score.summarise`, one read.\n\n{sentence(score)}\n\n"
            f"The released model alone: {of(model['correct'], model['n'])} correct (`cp_interval`, 95%: "
            f"{model['interval'][0]:.4f} to {model['interval'][1]:.4f}). {model['error_rule'].capitalize()}.\n")


# --- drill, calibration, cost ------------------------------------------------------------------

def drill(root: Path) -> str:
    data = load(root, DRILL)
    if data is None:
        return not_run(DRILL)

    def cells(name, s):
        delay = "none" if s["delay_median"] is None else (
            f"{s['delay_median']:g} ({s['delay_min']} to {s['delay_max']}), {s['drill_detected']} streams")
        return (name, f"{of(s['drill_detected'], s['drill_n'])} ({bound(s['drill_lower'])})",
                s["drill_alarm_before_swap"],
                f"{of(s['control_alarms'], s['control_n'])} ({bound(s['control_upper'])})", delay,
                f"{s['automated_after_alarm']:,} (at most {s['automated_after_alarm_max']} in one stream)")

    live = data["summary"]
    rows = [cells("live, `rl-ds-decide` and `rl-ds-audit`", live),
            cells("offline, the mode never changes", data["offline_summary"])]
    certified = any(row.get("certified_policy") for row in data["streams"])
    text = ("Source: `measured`. Functions `ops.replay.report` and `b18_audit.cusum`, bounds `cp_bound`, exact, "
            "one-sided, 95%. Unit: the stream.\n\n"
            + table(("Run", "Drill streams with an alarm after the swap (lower bound)", "Drill streams with an "
                     "alarm before the swap", "Control streams with an alarm (upper bound)",
                     "Audited decisions from swap to alarm, median (range)", "Automated after the alarm"), rows))
    text += (f"\nFinished live streams: {of(live['finished'], live['streams'])}. Live alarm positions equal to "
             f"the offline ones: {of(live.get('equal_offline', 0), live['streams'])}.\n")
    if not certified:
        text += "\n**The drill ran with an uncertified policy: nothing was certified in the calibration step.**\n"
    return text


def chart(root: Path) -> str:
    """How the audit chart behaves at a constant error rate, simulated here with a fixed seed."""
    import hashlib

    import numpy as np

    runs, cap = 20_000, 500
    brief = {0.10: "0.05", 0.07: "0.003", 0.25: "51", 0.27: "-", 0.30: "35"}
    after_swap = {"0.20": 50, "0.77": 192}  # automated share: audits expected in the 500 tasks after the swap
    up, down = np.log(0.25 / 0.10), np.log(0.75 / 0.90)
    rows = []
    for rate, stated in brief.items():
        key = f"20270101/triage/triage-v1/b18-chart-table/{rate:.2f}".encode()
        rng = np.random.Generator(np.random.PCG64(int.from_bytes(hashlib.sha256(key).digest()[:8], "big")))
        total, alarm = np.zeros(runs), np.full(runs, cap + 1)
        for audit in range(1, cap + 1):
            total = np.maximum(0.0, total + np.where(rng.random(runs) < rate, up, down))
            alarm[(total >= 6.0) & (alarm > cap)] = audit
        if rate == 0.27:
            for share, audits in after_swap.items():
                k = int((alarm <= audits).sum())
                rows.append((f"{rate:.2f}", f"alarm within {audits} audits, as after the swap at an automated share "
                             f"of {share}", f"{of(k, runs)} ({k / runs:.3f})", stated))
        elif rate <= 0.10:
            k = int((alarm <= cap).sum())
            rows.append((f"{rate:.2f}", f"false alarm within {cap} audits", f"{of(k, runs)} ({k / runs:.3f})", stated))
        else:
            rows.append((f"{rate:.2f}", "median audits to the alarm", f"{np.median(alarm):g}", stated))
    return (f"Source: `sim`, {runs:,} runs per row. Bernoulli CUSUM, in control at 0.10, tuned to 0.25, limit 6 in "
            "natural logarithms.\n\n" + table(("Error rate", "What", "Ours", "Brief"), rows))


def calibration(root: Path) -> str:
    report = load(root, REPORT)
    if report is None:
        return not_run(REPORT)
    from b18_certify.report import render

    return render(report, report["source"])


def cost(root: Path) -> str:
    rows = []
    for path in LIVE:
        file = root / path
        if not file.is_file():
            rows.append((Path(path).stem, "not run", "not run"))
            continue
        lines = [json.loads(line) for line in file.read_text(encoding="utf-8").splitlines() if line]
        rows.append((Path(path).stem, f"{len(lines):,}",
                     f"{sum((Decimal(line['cost_usd']) for line in lines), Decimal(0)):.4f}"))
    budget = load(root, BUDGET)
    calls = f"{of(budget['calls'], 2000)}, read {budget['read_at']}" if budget else "not run"
    return ("Source: `measured`. Sums of `cost_usd` in the result lines.\n\n"
            + table(("Suite", "Samples", "USD"), rows)
            + f"\nCalls counted in `rl-ds-budget`, smoke calls and repeats included: {calls}.\n")


def acceptance(root: Path) -> str:
    import yaml

    claims = yaml.safe_load((root / CLAIMS).read_text(encoding="utf-8"))["claims"]
    met = sum(claim["status"] == "met" for claim in claims)
    rows = [(claim["id"], claim["requirement"], claim["status"], claim["open"] or "-") for claim in claims]
    return (table(("Check", "Requirement", "Status", "What is missing"), rows)
            + f"\nMet: {of(met, len(claims))}. Risk, test and evidence path: `brief-18/{CLAIMS}`.\n")


TABLES = {
    "planning": planning, "simulation": simulation, "baseline": baseline, "certificate": certificate,
    "steps": steps, "llm": llm, "holdout": holdout, "chart": chart, "drill": drill, "calibration": calibration,
    "cost": cost, "acceptance": acceptance,
}


def fill(text: str, root: Path) -> str:
    """README text with every block rebuilt. Each table must have exactly one block."""
    names = [match.group(2) for match in BLOCK.finditer(text)]
    if sorted(names) != sorted(TABLES):
        raise ValueError(f"the blocks of the README differ from the tables: {sorted(names)}")
    return BLOCK.sub(lambda m: f"{m.group(1)}{TABLES[m.group(2)](root)}{m.group(4)}", text)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args(argv)
    readme = BRIEF / "README.md"
    old = readme.read_text(encoding="utf-8")
    new = fill(old, BRIEF)
    if args.check:
        print("unchanged" if old == new else "README.md differs: run tools/readme_tables.py")
        return 0 if old == new else 1
    readme.write_text(new, encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
