"""The job terraform-checks of ci.yml: every check that Terraform can do without AWS, over all roots.

    python brief-16/ci/terraform_checks.py [--terraform terraform.exe] [--only brief-16/infra/16-base]

A root is brief-NN/bootstrap or brief-NN/infra/<stack> with .tf files. Each one needs a committed lock file and
at least one test with a mocked provider.
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path

from repofiles import repo_files

ROOT = re.compile(r"(brief-\d\d/(?:bootstrap|infra/[^/]+))/[^/]+\.tf")


def find_roots(files):
    return sorted({m[1] for f in files if (m := ROOT.fullmatch(f))})


def layout_findings(files):
    roots = find_roots(files)
    found = []
    for root in roots:
        if f"{root}/.terraform.lock.hcl" not in files:
            found.append(f"{root}: no committed .terraform.lock.hcl")
        if not any(re.fullmatch(re.escape(root) + r"/(tests/)?[^/]+\.tftest\.hcl", f) for f in files):
            found.append(f"{root}: no test (*.tftest.hcl)")
    for name in files:
        if name.endswith(".tf") and not any(name.startswith(root + "/") for root in roots):
            found.append(f"{name}: outside a root, so nothing checks it")
    return found


def commands(root):
    return [
        ["init", "-backend=false", "-lockfile=readonly", "-input=false", "-no-color"],
        ["validate", "-no-color"],
        ["test", "-no-color"],
    ]


def main(argv, repo=None, files=None, run=subprocess.run):
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--terraform", default="terraform")
    parser.add_argument("--only", help="one root")
    options = parser.parse_args(argv)
    repo = Path(repo) if repo else Path(__file__).resolve().parents[2]
    files = repo_files(repo) if files is None else files

    failed = layout_findings(files)
    roots = [r for r in find_roots(files) if options.only in (None, r)]
    if options.only and not roots:
        failed.append(f"{options.only}: not a root")
    print(f"{len(roots)} roots", flush=True)

    def call(where, arguments):
        print(f"== {where}: {' '.join(arguments)}", flush=True)
        if run([options.terraform, *arguments], cwd=repo / where).returncode:
            failed.append(f"{where}: {arguments[0]} failed")
            return False
        return True

    for brief in sorted({r.split("/")[0] for r in roots}):
        call(brief, ["fmt", "-check", "-recursive", "-diff"])
    for root in roots:
        for arguments in commands(root):
            if not call(root, arguments):
                break
    for line in failed:
        print(f"FAILED {line}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
