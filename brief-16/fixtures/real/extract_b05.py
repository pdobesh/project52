"""Extract the results of Brief 5 as eval-result-v1 lines, without prompt or response text.

    PYTHONPATH=brief-16 python brief-16/fixtures/real/extract_b05.py --repo <clone of project45>

The source file holds model answers, so it is not copied. This script reads it with `git show` at the pinned
commit, checks its SHA-256 and writes b16-real-b05.ndjson and b16-real-b05.provenance.json. README.md here
says where every field comes from.
"""

import argparse
import hashlib
import json
import subprocess
from decimal import Decimal
from pathlib import Path

from labsim.core import write_ndjson

REPOSITORY = "pdobesh/project45"
COMMIT = "52795ded204d1c1bb8aeec3abb54106c61156360"
RESULTS = "results/agent/2026-12-15.json"
RESULTS_SHA256 = "f678e670163329d264e6ae1f2ddb7fe32b72f2475101fb9e6fdd651865520561"
PRICES = "triage-agent/pricing.json"
SUITE = "b16-real-b05"
ARMS = {"baseline": "rules", "single-shot": "single-shot", "tool": "tool"}


def git_show(repo, path):
    done = subprocess.run(["git", "-C", str(repo), "show", f"{COMMIT}:{path}"], check=True, capture_output=True)
    return done.stdout


def task_id(case):
    """The case names of Brief 5 name the fault, so the line carries a hash of the name."""
    return hashlib.sha256(f"{REPOSITORY}/case/{case}".encode()).hexdigest()[:16]


def outcome(correct, violation):
    if correct:
        return "correct"
    if violation == "model_error":
        return "no_answer"
    return "escalated" if violation else "wrong"


def rows(results, prices):
    price = prices["usd_per_1k_tokens"]["on_demand"]
    if prices["source"]["publication_date"] != results["pricing_publication_date"]:
        raise SystemExit("the price list is not the one the results were computed with")
    stamp = results["generated_at"].replace("-", "").replace(":", "")
    out, cost = [], dict.fromkeys(ARMS, Decimal(0))
    for run in results["runs"]:
        expected = results["by_case"][run["case"]]["expected"].split("/")[0]
        correct = run["final"]["root_cause"] == expected
        usd = (Decimal(price["input"]) * run["input_tokens"] + Decimal(price["output"]) * run["output_tokens"]) / 1000
        cost[run["mode"]] += usd
        out.append({
            "run_id": f"b05-{stamp}-{RESULTS_SHA256[:8]}",
            "suite_id": SUITE,
            "task_id": task_id(run["case"]),
            "arm": ARMS[run["mode"]],
            "source": "real",
            "taskset_sha256": None,
            "plan_sha256": None,
            "config_hash": None,
            "trial_no": run["run"],
            "outcome": outcome(correct, run["violation"]),
            "is_correct": correct,
            "violation": run["violation"] is not None,
            "synthetic": True,
            "input_tokens": run["input_tokens"],
            "output_tokens": run["output_tokens"],
            "cost_usd": f"{usd:.10f}",
            "latency_ms": run["latency_ms"],
            "occurred_at": results["generated_at"],
        })
    for mode, total in cost.items():
        if total != Decimal(results["modes"][mode]["total"]["cost_usd"]):
            raise SystemExit(f"the cost of {mode} does not add up to the total in the source")
    return sorted(out, key=lambda r: (r["arm"], r["task_id"], r["trial_no"]))


def provenance(results_bytes, prices_bytes, target):
    def source(path, data):
        return {"path": path, "sha256": hashlib.sha256(data).hexdigest(), "bytes": len(data)}

    return {
        "suite_id": SUITE,
        "title": "Brief 5",
        "baseline_arm": "rules",
        "headline_arm": "single-shot",
        "repository": REPOSITORY,
        "commit": COMMIT,
        "sources": [source(RESULTS, results_bytes), source(PRICES, prices_bytes)],
        "raw_file_copied": False,
        "reason": "The source holds model answers (raw_proposal, detail). Only the fields listed in README.md are taken.",
        "extracted_by": "brief-16/fixtures/real/extract_b05.py",
        "file": target.name,
        "file_sha256": hashlib.sha256(target.read_bytes()).hexdigest(),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--repo", required=True, help="path of a clone of project45")
    parser.add_argument("--out", type=Path, default=Path(__file__).parent)
    args = parser.parse_args()

    results_bytes, prices_bytes = git_show(args.repo, RESULTS), git_show(args.repo, PRICES)
    if hashlib.sha256(results_bytes).hexdigest() != RESULTS_SHA256:
        raise SystemExit("the source file does not have the pinned SHA-256")
    target = args.out / f"{SUITE}.ndjson"
    write_ndjson(target, rows(json.loads(results_bytes), json.loads(prices_bytes)))
    text = json.dumps(provenance(results_bytes, prices_bytes, target), indent=2, sort_keys=True) + "\n"
    (args.out / f"{SUITE}.provenance.json").write_bytes(text.encode())
    print(f"{target.name}: {len(target.read_text(encoding='utf-8').splitlines())} lines")


if __name__ == "__main__":
    main()
