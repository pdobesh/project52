"""Cost estimate from measured use (plan step 18). No AWS; every measured number is an argument.

    python tools/cost.py --release-log <folder of the release run> --billed-ms <mean billed ms>
        --stored-bytes <n> --log-bytes <n> --storage-usd-gb-month <p> --logs-usd-gb-month <p>

--billed-ms is the mean billed duration of rl-ds-model from its REPORT log lines; bytes come from the
bucket listings and the log groups. Lambda and alarm prices are those of reference-ds-stack.md A6; the
storage and log prices are not in that table, so they are given from the price pages. Free allowances are
not subtracted. Writes results/detail/b17-cost.json.
"""
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

USD_PER_GB_SECOND = 0.0000166667
USD_PER_REQUEST = 0.20 / 1_000_000
USD_PER_ALARM_MONTH = 0.10
MEMORY_GB = 1.0  # memory_size 1024 of rl-ds-model in infra/17-serve
ALARMS = 2
DAYS_PER_MONTH = 30


def cost(requests, billed_ms, stored_bytes, log_bytes, storage_price, logs_price):
    release = requests * (billed_ms / 1000 * MEMORY_GB * USD_PER_GB_SECOND + USD_PER_REQUEST)
    month = (ALARMS * USD_PER_ALARM_MONTH + stored_bytes / 1e9 * storage_price
             + log_bytes / 1e9 * logs_price)
    return {"usd_per_release": f"{release:.6f}", "usd_per_idle_day": f"{month / DAYS_PER_MONTH:.6f}",
            "basis": {"requests": requests, "billed_ms": billed_ms, "stored_bytes": stored_bytes,
                      "log_bytes": log_bytes, "storage_usd_gb_month": storage_price,
                      "logs_usd_gb_month": logs_price}}


def requests_of(folder):
    """Golden requests of the gate and replayed requests of the canary."""
    record = json.loads((folder / "release.json").read_text(encoding="utf-8"))
    with open(folder / "inference-log.jsonl", encoding="utf-8") as handle:
        return record["gate"]["n"] + sum(1 for line in handle if line.strip())


def main(argv=None, results=ROOT / "results"):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--release-log", type=Path, required=True)
    for name, kind in (("--billed-ms", float), ("--stored-bytes", int), ("--log-bytes", int),
                       ("--storage-usd-gb-month", float), ("--logs-usd-gb-month", float)):
        parser.add_argument(name, type=kind, required=True)
    args = parser.parse_args(argv)
    found = cost(requests_of(args.release_log), args.billed_ms, args.stored_bytes, args.log_bytes,
                 args.storage_usd_gb_month, args.logs_usd_gb_month)
    (results / "detail").mkdir(parents=True, exist_ok=True)
    (results / "detail" / "b17-cost.json").write_bytes(
        (json.dumps(found, sort_keys=True, indent=2) + "\n").encode("utf-8"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
