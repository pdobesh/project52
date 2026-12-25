"""One call of the local backend: job as JSON on stdin, answer as JSON on stdout."""

from __future__ import annotations

import json
import sys


def execute(job: dict) -> dict:
    from b20_exec.local import run_local

    extra = {k: job[k] for k in ("scratch", "listing") if job.get(k)}
    if "listing" in extra:
        from pathlib import Path

        extra["listing"] = Path(extra["listing"])
    return run_local(code=job["code"], tables=job["tables"], contract=job["contract"],
                     seeds=job["seeds"], question_id=job["question_id"],
                     table_set_id=job["table_set_id"], run_id=job["run_id"], **extra)


if __name__ == "__main__":
    sys.stdout.write(json.dumps(execute(json.load(sys.stdin))))
