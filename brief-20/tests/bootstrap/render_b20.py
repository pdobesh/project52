"""Render the policy templates of Brief 20 with placeholders; `--write` regenerates the golden files.

    python3 tests/bootstrap/render_b20.py --write     from brief-20/

A golden file is never edited by hand: change the template, write again and read the diff.
"""

import json
import re
import sys
from pathlib import Path

BRIEF = Path(__file__).resolve().parents[2]
POLICIES = BRIEF / "bootstrap" / "policies"
GOLDEN = Path(__file__).resolve().parent / "golden"

# The template variables of ds-interfaces-v1.md, section 2.
VARIABLES = {
    "partition": "aws",
    "region": "eu-north-1",
    "account_id": "<ACCT>",
    "registry_bucket": "rl-ds-registry-<ACCT>-eu-north-1",
    "runs_bucket": "rl-ds-runs-<ACCT>-eu-north-1",
    "holdout_bucket": "rl-ds-holdout-<ACCT>-eu-north-1",
    "state_bucket": "tfstate-<ACCT>-eu-north-1",
}


def render(source: str) -> dict:
    """An unknown variable is a KeyError; any other use of `${` or `%{` is a ValueError."""
    text = re.sub(r"\$\{([a-z_]+)\}", lambda m: VARIABLES[m.group(1)], source)
    if "${" in text or "%{" in text:
        raise ValueError("only ${name} placeholders, no directive and no function")
    return json.loads(text)


def templates() -> dict[str, dict]:
    return {path.name.removesuffix(".json.tftpl"): render(path.read_text(encoding="utf-8"))
            for path in sorted(POLICIES.glob("*.json.tftpl"))}


def golden_text(document: dict) -> str:
    return json.dumps(document, indent=2, sort_keys=True) + "\n"


if __name__ == "__main__":
    if sys.argv[1:] != ["--write"]:
        sys.exit(__doc__)
    GOLDEN.mkdir(exist_ok=True)
    documents = templates()
    for name, document in documents.items():
        (GOLDEN / f"{name}.json").write_bytes(golden_text(document).encode())
    for stale in GOLDEN.glob("*.json"):
        if stale.stem not in documents:
            stale.unlink()
