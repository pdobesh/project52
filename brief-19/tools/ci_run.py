"""Records one GitHub CI run as evidence, from the JSON of `gh.exe run view`. It does not call GitHub.

    gh.exe run view <run> --json databaseId,headSha,conclusion,workflowName,jobs \
      | python3 brief-19/tools/ci_run.py

The input is a file name or stdin. The record goes to validation/evidence/ci-run.json and holds only the run
number, the commit, the conclusion and each job's name and conclusion; every other field is dropped, and an
error message never repeats the input. A failed run is recorded as failed. An existing record is kept.
"""

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RECORD = "validation/evidence/ci-run.json"
SCHEMA = "b19-ci-run/v1"
WORKFLOW = "ci"
CONCLUSIONS = ("success", "failure", "cancelled", "skipped", "timed_out", "neutral", "action_required",
               "startup_failure", "stale")
# No "@", quotes or backslash, and no run of 12 digits (an account ID).
JOB_NAME = re.compile(r"(?!.*\d{12})[A-Za-z0-9 _.,:()/-]{1,100}")
COMMIT = re.compile(r"[0-9a-f]{40}")


class CiRunError(Exception):
    pass


def record(data):
    """The record of a finished `ci` run, built from allowed fields only."""
    try:
        run = json.loads(data.decode("utf-8-sig"))
        number, commit, conclusion = run["databaseId"], run["headSha"], run["conclusion"]
        workflow = run["workflowName"]
        jobs = [(job["name"], job["conclusion"]) for job in run["jobs"]]
    except (ValueError, KeyError, TypeError):
        raise CiRunError("the input is not the JSON of `gh run view --json "
                         "databaseId,headSha,conclusion,workflowName,jobs`") from None
    if workflow != WORKFLOW:
        raise CiRunError(f"the run is not of the workflow {WORKFLOW!r}")
    if type(number) is not int or number <= 0:
        raise CiRunError("databaseId is not a run number")
    if not (isinstance(commit, str) and COMMIT.fullmatch(commit)):
        raise CiRunError("headSha is not a full commit hash")
    if conclusion not in CONCLUSIONS:
        raise CiRunError("the run has no known conclusion: is it finished?")
    if not jobs:
        raise CiRunError("the run has no jobs")
    for name, result in jobs:
        if not (isinstance(name, str) and JOB_NAME.fullmatch(name)):
            raise CiRunError("a job name holds characters that are not recorded")
        if result not in CONCLUSIONS:
            raise CiRunError("a job has no known conclusion")
    return {"schema": SCHEMA, "workflow": WORKFLOW, "run": number, "commit": commit, "conclusion": conclusion,
            "jobs": [{"name": name, "conclusion": result} for name, result in jobs]}


def main(argv=(), root=ROOT, stdin=None):
    if len(argv) > 1 or (argv and argv[0].startswith("-") and argv[0] != "-"):
        print("usage: python ci_run.py [FILE|-]", file=sys.stderr)
        return 2
    target = Path(root) / RECORD
    try:
        if argv and argv[0] != "-":
            data = Path(argv[0]).read_bytes()
        else:
            data = (stdin or sys.stdin.buffer).read()
        found = record(data)
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("xb") as out:
            out.write((json.dumps(found, indent=1, sort_keys=True) + "\n").encode("utf-8"))
    except CiRunError as error:
        print(f"ci_run: {error}", file=sys.stderr)
        return 1
    except FileExistsError:
        print(f"ci_run: {RECORD} exists and is kept; remove it to record another run", file=sys.stderr)
        return 1
    except OSError as error:
        print(f"ci_run: {type(error).__name__}", file=sys.stderr)
        return 1
    print(f"ci_run: wrote {RECORD}: run {found['run']}, {found['conclusion']}, {len(found['jobs'])} jobs")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
