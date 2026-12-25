"""One job of ci.yml: runs brief-NN/ci/offline.sh, or says why there is nothing to run.

    python brief-16/ci/brief_job.py 17                      the required job of Brief 17
    python brief-16/ci/brief_job.py 19 --heavy              the optional job, brief-19/ci/heavy.sh
    python brief-16/ci/brief_job.py 16 --heavy --shard 2/8  one of eight shards

A brief whose folder holds only BRIEF.md and PLAN.md has not started and passes. With any other file the
script has to exist. The script gets a shard in the variable SHARD.
"""

from __future__ import annotations

import argparse
import importlib.util
import os
import re
import subprocess
import sys
from pathlib import Path

from repofiles import BRIEFS, repo_files

PLANNING = {"BRIEF.md", "PLAN.md"}


def decide(files, brief, script):
    """`files` are the paths of the repository. Returns "run", "not started" or "missing"."""
    prefix = f"brief-{brief}/"
    own = {f[len(prefix):] for f in files if f.startswith(prefix)}
    if not own:
        return "missing"
    if f"ci/{script}" in own:
        return "run"
    return "not started" if own <= PLANNING else "missing"


def environment_findings(environ, find_spec=importlib.util.find_spec):
    """What an offline job must not have. Names only, never a value."""
    found = [f"the variable {n} is set" for n in sorted(environ) if n.startswith("AWS_")]
    found += [f"the variable {n} is set" for n in ("ACTIONS_ID_TOKEN_REQUEST_URL",) if n in environ]
    found += [f"{m} is installed" for m in ("boto3", "botocore") if find_spec(m)]
    return found


def shard(text):
    match = re.fullmatch(r"([1-9]\d{0,3})/([1-9]\d{0,3})", text)
    if not match or int(match[1]) > int(match[2]):
        raise argparse.ArgumentTypeError("a shard is k/n with 1 <= k <= n, for example 2/8")
    return text


def main(argv, root=None, files=None, environ=None, run=subprocess.run, find_spec=importlib.util.find_spec):
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("brief", type=int, choices=BRIEFS)
    parser.add_argument("--heavy", action="store_true")
    parser.add_argument("--shard", type=shard, default="1/1")
    options = parser.parse_args(argv)

    root = Path(root) if root else Path(__file__).resolve().parents[2]
    files = repo_files(root) if files is None else files
    environ = dict(os.environ if environ is None else environ)
    script = "heavy.sh" if options.heavy else "offline.sh"
    path = f"brief-{options.brief}/ci/{script}"

    decision = decide(files, options.brief, script)
    if decision == "not started":
        print(f"brief-{options.brief}: not started")
        return 0
    if decision == "missing":
        print(f"{path}: missing")
        return 1
    problems = environment_findings(environ, find_spec)
    if problems:
        print(f"{path} runs without AWS, but " + "; ".join(problems))
        return 1
    if options.heavy:
        environ["SHARD"] = options.shard
    print(f"{path}", flush=True)
    code = run(["bash", f"ci/{script}"], cwd=root / f"brief-{options.brief}", env=environ).returncode
    print(f"{path}: exit code {code}")
    return 1 if code else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
