"""What evals-live.yml does around `run_live.sh`: check the inputs, hold the lease, start the script.

    python -m evalqueue.job check      inputs only, before the job gets AWS credentials
    python -m evalqueue.job run        take the lease, renew it every minute, run the script, release the lease
    python -m evalqueue.job release    release the lease if this job still holds it (a cancelled job)

Inputs come from the environment, never from the command line: INPUT_BRIEF, INPUT_SUITE, INPUT_RESUME_RUN_ID.
"""

from __future__ import annotations

import os
import re
import secrets
import signal
import subprocess
import sys
from pathlib import Path

from .base import (
    BRIEF_CAPS,
    EXIT_AGAIN,
    EXIT_DONE,
    EXIT_LEASE,
    RENEW_SECONDS,
    RUN_ID,
    SUITE_ID,
    QueueError,
    Refused,
    RunSettings,
    SystemClock,
    job_deadline,
    utc,
)
from .lease import Keeper, LeaseClient

ROOT = Path(__file__).resolve().parents[2]


def check_inputs(environ, root: Path = ROOT) -> tuple[int, str, str | None]:
    brief = environ.get("INPUT_BRIEF", "")
    suite = environ.get("INPUT_SUITE", "")
    resume = environ.get("INPUT_RESUME_RUN_ID", "")
    if not re.fullmatch(r"[0-9]{2}", brief) or not BRIEF_CAPS.get(int(brief)):
        raise Refused("brief must be 16, 17, 18 or 20")
    if not SUITE_ID.fullmatch(f"b{brief}-{suite}"):
        raise Refused("suite must have lower-case letters, digits and hyphens and start with a letter")
    if resume:
        match = RUN_ID.fullmatch(resume)
        if not match or match[1] != brief:
            raise Refused("resume_run_id must be a run ID of the same brief")
    if not (root / f"brief-{brief}" / "evals" / "run_live.sh").is_file():
        raise Refused(f"brief-{brief}/evals/run_live.sh does not exist")
    return int(brief), suite, resume or None


def job_holder(environ) -> str:
    """One holder per job attempt, not per run: a resumed run must not inherit the lease of a dead job."""
    run, attempt = environ.get("GITHUB_RUN_ID", ""), environ.get("GITHUB_RUN_ATTEMPT", "")
    if not run.isdigit() or not attempt.isdigit():
        raise Refused("GITHUB_RUN_ID or GITHUB_RUN_ATTEMPT is not set")
    return f"gha-{run}-{attempt}"


def new_run_id(brief: int, clock) -> str:
    return f"b{brief}-{clock.now():%Y%m%dT%H%M%SZ}-{secrets.token_hex(4)}"


def script_environment(environ, settings: RunSettings, bucket: str, root: Path) -> dict:
    inputs = ("INPUT_BRIEF", "INPUT_SUITE", "INPUT_RESUME_RUN_ID")
    return {
        **{name: value for name, value in environ.items() if name not in inputs},
        "PYTHONPATH": str(root / "brief-16"),
        "EVALQ_RUN_ID": settings.run_id,
        "EVALQ_BRIEF": str(settings.brief),
        "EVALQ_HOLDER": settings.holder,
        "EVALQ_CALL_CAP": str(settings.call_cap),
        "EVALQ_RUNS_BUCKET": bucket,
        "EVALQ_RUNS_PREFIX": settings.prefix,
        "EVALQ_DEADLINE": utc(settings.deadline),
        "EVALQ_RPM_CAP": str(settings.rpm_cap),
    }


def summary(environ, text: str) -> None:
    print(text, flush=True)
    path = environ.get("GITHUB_STEP_SUMMARY")
    if path:
        with open(path, "a", encoding="utf-8", newline="\n") as file:
            file.write(text + "\n")


def run(environ, lease_store, rpm_cap, *, clock=None, root: Path = ROOT, start=None, every=RENEW_SECONDS) -> int:
    """`rpm_cap` is a function, so that a parameter that cannot be read stops the job before it takes the lease."""
    clock = clock or SystemClock()
    brief, suite, resume = check_inputs(environ, root)
    bucket = environ.get("EVALQ_RUNS_BUCKET", "")
    if not bucket:
        raise Refused("EVALQ_RUNS_BUCKET is not set")
    settings = RunSettings(
        run_id=resume or new_run_id(brief, clock),
        holder=job_holder(environ),
        call_cap=BRIEF_CAPS[brief],
        deadline=job_deadline(clock.now()),
        rpm_cap=rpm_cap(),
    )
    lease = LeaseClient(lease_store, settings.holder, clock)
    if not lease.take():
        summary(environ, "The queue is taken: another job holds the lease `bedrock-queue`. No model call was made.")
        return EXIT_LEASE
    try:
        summary(environ, f"Run `{settings.run_id}`, suite `b{brief}-{suite}`.")
        command = ["bash", "evals/run_live.sh", suite] + (["--resume", resume] if resume else [])
        with Keeper(lease, every=every):
            code = (start or subprocess.call)(
                command,
                cwd=str(root / f"brief-{brief}"),
                env=script_environment(environ, settings, bucket, root),
            )
    finally:
        lease.release()
    if code == EXIT_AGAIN:
        summary(environ, f"Not finished (exit code 75): start again with resume_run_id `{settings.run_id}`.")
    elif code != EXIT_DONE:
        summary(environ, f"Stopped with exit code {code}. Check the log before you resume `{settings.run_id}`.")
    return code


def main(argv: list[str], environ=os.environ) -> int:
    if argv not in (["check"], ["run"], ["release"]):
        print("usage: python -m evalqueue.job check|run|release", file=sys.stderr)
        return 2
    # A cancelled job gets SIGINT, then SIGTERM; as an exception it still runs the release.
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))
    try:
        if argv == ["check"]:
            check_inputs(environ)
            return EXIT_DONE
        from .aws import DynamoLeaseStore, make_client, read_rpm_cap

        store = DynamoLeaseStore(make_client("dynamodb"))
        if argv == ["release"]:
            released = LeaseClient(store, job_holder(environ), SystemClock()).release()
            print("lease released" if released else "this job holds no lease")
            return EXIT_DONE
        return run(environ, store, lambda: read_rpm_cap(make_client("ssm")))
    except QueueError as error:
        print(f"evalqueue: {type(error).__name__}: {error}", file=sys.stderr)
        return error.exit_code


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
