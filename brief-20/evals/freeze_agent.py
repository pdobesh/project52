"""Write `agent-freeze-v1.json`: the hashes that a live run must meet. Committed before the first model call.

    python -m evals.freeze_agent --sandbox-package-sha256 <hex> --analyst-package-sha256 <hex> --commit <hex>

Both task sets must be in the repository. It calls nothing.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

from b20_agent import view
from evals import run_suite


def freeze(config: dict, tasksets: dict, packages: dict, commit: str) -> dict:
    """`tasksets` is {suite: taskset_sha256}."""
    return {
        "schema": "b20-agent-freeze/v1",
        "prompt_sha256": view.prompt_sha256(),
        "package_sha256": packages,
        "config_hash": {suite: run_suite.config_hash(config, suite, digest, packages)
                        for suite, digest in sorted(tasksets.items())},
        "commit": commit,
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="freeze_agent", description=__doc__)
    parser.add_argument("--sandbox-package-sha256", required=True)
    parser.add_argument("--analyst-package-sha256", required=True)
    parser.add_argument("--commit", required=True, help="commit that holds the frozen sources")
    args = parser.parse_args(argv)
    packages = {"sandbox": args.sandbox_package_sha256, "analyst": args.analyst_package_sha256}
    if not all(re.fullmatch(r"[0-9a-f]{64}", value) for value in packages.values()):
        parser.error("a package hash has 64 hex characters")
    if not re.fullmatch(r"[0-9a-f]{7,40}", args.commit):
        parser.error("the commit is 7 to 40 hex characters")
    config = run_suite.load_config()
    try:
        tasksets = {name: run_suite.checked_files(run_suite.BRIEF / suite["taskset"],
                                                  ["tasks.ndjson", "labels.ndjson"])
                    for name, suite in config["suites"].items()}
    except run_suite.NotReady as error:
        print(f"refused: {error}", file=sys.stderr)
        return 2
    text = json.dumps(freeze(config, tasksets, packages, args.commit), indent=2, sort_keys=True) + "\n"
    Path(run_suite.FREEZE_PATH).write_bytes(text.encode())
    print(f"written: {run_suite.FREEZE_PATH.name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
