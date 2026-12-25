"""The job `ci`: green only when every job it needs succeeded. NEEDS holds toJSON(needs) of the workflow."""

from __future__ import annotations

import json
import os
import sys

EXPECTED = {"brief-16", "brief-17", "brief-18", "brief-19", "brief-20", "guards", "terraform-checks"}


def problems(needs):
    """Skipped and cancelled count as failed: GitHub would take a skipped required job for a success."""
    found = [f"{name}: not in needs" for name in sorted(EXPECTED - set(needs))]
    for name, job in sorted(needs.items()):
        if job.get("result") != "success":
            found.append(f"{name}: {job.get('result')}")
    return found


def main():
    needs = json.loads(os.environ["NEEDS"])
    for name in sorted(needs):
        print(f"{name}: {needs[name].get('result')}")
    found = problems(needs)
    for line in found:
        print(f"FAILED {line}")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
