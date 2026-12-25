"""The pull request comment of terraform.yml, in two steps, so that no job has both an AWS role and a write token.

    python brief-16/ops/plan_comment.py section        plan job: mask tf.log, print it, short form as output
    python brief-16/ops/plan_comment.py body <file>    comment job: one comment from the outputs ($NEEDS)

$NEEDS is toJSON(needs). Everything is masked in the plan job, before it leaves it.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
from mask import mask  # noqa: E402

LIMIT = 10_000  # characters per stack: five stacks fit in one comment (65,536) and in one variable
SUMMARY = re.compile(r"^(Plan: .*|No changes\..*)$", re.MULTILINE)


def section(log: str, account: str | None) -> tuple[str, str]:
    """The whole masked log, and the part for the comment."""
    text = mask(log, account)
    found = SUMMARY.search(text)
    headline = found.group(1) if found else "No plan: see the log of the job."
    # A fence in a resource value would end the code block of the comment.
    short = text.replace("```", "'''")
    if len(short) > LIMIT:
        short = "(the beginning is only in the log of the job)\n" + short[-LIMIT:]
    return text, f"**{headline}**\n\n```text\n{short}\n```"


def body(needs: dict) -> str:
    parts = ["## Terraform plans"]
    for job in sorted(name for name in needs if name.startswith("plan-")):
        result = needs[job].get("result", "")
        if result == "skipped":
            continue
        text = needs[job].get("outputs", {}).get("comment") or "No output: see the log of the job."
        parts.append(f"<details><summary>{job.removeprefix('plan-')}: {result}</summary>\n\n{text}\n\n</details>")
    if len(parts) == 1:
        parts.append("No stack was planned.")
    return "\n\n".join(parts) + "\n"


def main(argv: list[str], env=os.environ) -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    if len(argv) == 1 and argv[0] == "section":
        log = Path(env["RUNNER_TEMP"]) / "tf.log"
        # Without the account ID there was no role, so there is no log either.
        account = env.get("MASK_ACCOUNT_ID")
        if not log.is_file() or not account:
            print("plan_comment: there is no Terraform output")
            return 0
        full, short = section(log.read_text(encoding="utf-8", errors="replace"), account)
        print(full)
        with open(env["GITHUB_OUTPUT"], "a", encoding="utf-8") as file:
            # The delimiter cannot stand in the text: the hash of the text is part of it.
            end = "END_" + hashlib.sha256(short.encode()).hexdigest()
            file.write(f"comment<<{end}\n{short}\n{end}\n")
        return 0
    if len(argv) == 2 and argv[0] == "body":
        Path(argv[1]).write_text(body(json.loads(env["NEEDS"])), encoding="utf-8")
        return 0
    print("plan_comment: give section, or body and a file", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
