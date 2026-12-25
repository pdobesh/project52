"""Step 15: check the committed score of the holdout and say what it means. No AWS, no labels.

    python -m holdout.reading results/holdout-score-v1.json [--sha256 <hash from the job log>]

The file is never edited by hand. When a figure does not follow from its counts, this tool fails and the holdout is
not read again: the counts stand, and the wrong figure goes into plan/deviations.md.
"""

import argparse
import hashlib
import json
import sys
from pathlib import Path

from b18_certify.stats import binom_cdf, cp_interval
from holdout.score import policy_block


def contradiction_threshold(m: int, x: float = 0.10, delta: float = 0.05) -> int | None:
    """Smallest k that contradicts the certificate: P(Bin(m, X) >= k) < delta. None when no k does."""
    return next((k for k in range(1, m + 1) if 1 - binom_cdf(k - 1, m, x) < delta), None)


def problems(score: dict) -> list[str]:
    """Figures of the file that do not follow from its own counts."""
    policy, model = score["policy"], score["model"]
    if not 0 <= policy["errors_k"] <= policy["automated_m"] <= score["n_tasks"]:
        return ["the counts of the policy are impossible"]
    if not 0 <= model["correct"] <= model["n"] == score["n_tasks"]:
        return ["the counts of the model are impossible"]
    found = []
    if policy["automated_m"] and not policy["certified"]:
        found.append("automated tasks without a certificate")
    expected = policy_block(
        policy["certified"], policy["x"], policy["delta"], policy["automated_m"], policy["errors_k"])
    found += [f"policy.{name} does not follow from the counts"
              for name in ("lower_bound", "upper_bound", "contradicted") if policy[name] != expected[name]]
    if model["interval"] != [round(value, 6) for value in cp_interval(model["correct"], model["n"])]:
        found.append("model.interval does not follow from the counts")
    return found


def sentence(score: dict) -> str:
    policy = score["policy"]
    m, k, x = policy["automated_m"], policy["errors_k"], policy["x"]
    if not policy["certified"]:
        return "Nothing was certified, so the holdout has no certificate to contradict."
    if m == 0:
        return "The policy automated no holdout task, so the holdout says nothing about the certificate."
    counts = (f"{k} errors in {m} automated decisions, exact one-sided {1 - policy['delta']:.0%} bounds "
              f"{policy['lower_bound']:.4f} and {policy['upper_bound']:.4f}")
    if policy["contradicted"]:
        return f"The certificate is contradicted: {counts}; the lower bound is above {x:.2f}."
    if policy["upper_bound"] <= x:
        return f"The holdout does not contradict the certificate: {counts}; the upper bound is at most {x:.2f}."
    return (f"The holdout does not contradict the certificate, and does not support it on its own: {counts}; "
            f"{x:.2f} lies between them.")


def main(arguments: list[str]) -> int:
    parser = argparse.ArgumentParser(description="Check and read the score of the holdout")
    parser.add_argument("file", type=Path)
    parser.add_argument("--sha256", help="hash that the job printed")
    options = parser.parse_args(arguments)
    raw = options.file.read_bytes()
    if options.sha256 and hashlib.sha256(raw).hexdigest() != options.sha256:
        print("reading: the file is not the one the job wrote", file=sys.stderr)
        return 1
    score = json.loads(raw)
    found = problems(score)
    if found:
        print("\n".join(f"reading: {problem}" for problem in found), file=sys.stderr)
        return 1
    model = score["model"]
    print(sentence(score))
    print(f"Released model: {model['correct']} of {model['n']} correct, exact 95% interval "
          f"{model['interval'][0]:.4f} to {model['interval'][1]:.4f} ({model['error_rule']}).")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
