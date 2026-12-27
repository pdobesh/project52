"""Freeze the agent after the tag of the plan and before the first model call, or check the freeze.

    python3 tools/freeze_agent.py write --sandbox-package-sha256 <hex> --analyst-package-sha256 <hex>
    python3 tools/freeze_agent.py check [--sandbox-package-sha256 <hex> --analyst-package-sha256 <hex>]

The package hashes are those of the deployed zips, as the build job of `terraform.yml` prints them.
`write` refuses unless the tag of the plan is an ancestor of HEAD, everything that the configuration hash
covers is committed, and both task sets match their SHA256SUMS. The content of the file comes from
`evals.freeze_agent.freeze`. It calls no AWS.
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

BRIEF = Path(__file__).resolve().parents[1]
ROOT = BRIEF.parent
for _path in (BRIEF, ROOT / "brief-16"):
    if str(_path) not in sys.path:
        sys.path.append(str(_path))

from b20_agent import view  # noqa: E402
from evals import freeze_agent, run_suite  # noqa: E402

PLAN_TAG = "plan-b20-v1"
SCHEMA = "b20-agent-freeze/v1"
PACKAGES = ("sandbox", "analyst")


def covered_paths(config: dict) -> list[str]:
    """What the configuration hash and the task sets are computed from, relative to the repository."""
    names = [*run_suite.SOURCE_DIRS, *run_suite.SOURCE_FILES,
             run_suite.EXECUTOR_CONTRACT.relative_to(run_suite.BRIEF).as_posix()]
    for suite in config["suites"].values():
        names.append(suite["taskset"])
        if suite["fresh"]:  # its tables are generated and ignored by Git; the run reads only these files
            names += [f"{suite['fresh']}/{name}" for name in ("SHA256SUMS", "sets.ndjson", "labels.ndjson")]
    return sorted({f"{BRIEF.name}/{name}" for name in names}) + ["brief-16/evalqueue"]


def _git(root: Path, *arguments: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "--no-optional-locks", "-c", "core.fileMode=false", "-C", str(root), *arguments],
                          capture_output=True, text=True, encoding="utf-8")


def repository_problems(root: Path, paths: list[str]) -> list[str]:
    """Untracked and ignored files count too: the hash reads the folders, not the index."""
    status = _git(root, "status", "--porcelain", "--untracked-files=all", "--ignored", "--", *paths)
    if status.returncode:
        return ["git status failed"]
    found = [f"not committed: {line[3:]}" for line in status.stdout.splitlines()
             if "__pycache__" not in line and not line.endswith(".pyc")]
    tag = f"refs/tags/{PLAN_TAG}^{{commit}}"
    if _git(root, "rev-parse", "--quiet", "--verify", tag).returncode:
        found.append(f"the tag {PLAN_TAG} does not exist; the agent is frozen after it")
    elif _git(root, "merge-base", "--is-ancestor", tag, "HEAD").returncode:
        found.append(f"the tag {PLAN_TAG} is not an ancestor of HEAD")
    return found


def task_sets(config: dict) -> dict:
    """{suite: taskset_sha256}, after the checks that the live run makes of the files."""
    found = {}
    for name, suite in config["suites"].items():
        fresh = None if suite["fresh"] is None else run_suite.BRIEF / suite["fresh"]
        loaded = run_suite.load_taskset(run_suite.BRIEF / suite["taskset"], fresh)
        if len(loaded["tasks"]) != suite["questions"]:
            raise run_suite.NotReady(f"the task set of {name} has not {suite['questions']} questions")
        found[name] = loaded["sha256"]
    return found


def differences(path: Path, config: dict, tasksets: dict, packages: dict | None = None) -> list[str]:
    """Why the live run would refuse the freeze, for every suite; `packages` are the deployed ones."""
    if not path.is_file():
        return [f"{path.name} is missing"]
    try:
        stored = json.loads(path.read_text(encoding="utf-8"))
        frozen = {name: stored["package_sha256"][name] for name in PACKAGES}
        found = [] if stored["schema"] == SCHEMA else ["another schema"]
        if stored["prompt_sha256"] != view.prompt_sha256():
            found.append("the prompt is not the frozen one")
        for suite, digest in sorted(tasksets.items()):
            if stored["config_hash"].get(suite) != run_suite.config_hash(config, suite, digest, frozen):
                found.append(f"the configuration of {suite} is not the frozen one")
    except (ValueError, KeyError, TypeError, AttributeError):
        return [f"{path.name} is not a freeze file"]
    for name, value in (packages or {}).items():
        if frozen[name] != value:
            found.append(f"the {name} package is not the frozen one")
    return found


def arguments(argv) -> tuple[argparse.Namespace, dict]:
    parser = argparse.ArgumentParser(prog="freeze_agent", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("mode", choices=("write", "check"))
    for name in PACKAGES:
        parser.add_argument(f"--{name}-package-sha256", metavar="HEX")
    parser.add_argument("--replace", action="store_true",
                        help="write over an earlier freeze, after a defect of the tool (plan/deviations.md)")
    args = parser.parse_args(argv)
    packages = {name: getattr(args, f"{name}_package_sha256") for name in PACKAGES}
    packages = {name: value for name, value in packages.items() if value is not None}
    if not all(re.fullmatch(r"[0-9a-f]{64}", value) for value in packages.values()):
        parser.error("a package hash has 64 hex characters")
    if args.mode == "write" and len(packages) != len(PACKAGES):
        parser.error("write needs both package hashes")
    return args, packages


def main(argv=None) -> int:
    args, packages = arguments(argv)
    path = run_suite.FREEZE_PATH
    config = run_suite.load_config()
    refused = 1 if args.mode == "check" else 2
    found = []
    if args.mode == "write":  # before the task sets, which take minutes to hash on a Windows drive
        found = repository_problems(ROOT, covered_paths(config))
        if path.exists() and not args.replace:
            found.append(f"{path.name} exists; --replace only with a line in plan/deviations.md")
    if not found:
        try:
            tasksets = task_sets(config)
        except run_suite.NotReady as error:
            found = [str(error)]
    if not found and args.mode == "check":
        found = differences(path, config, tasksets, packages)
    if found:
        print("\n".join(f"refused: {line}" for line in found), file=sys.stderr)
        return refused
    if args.mode == "check":
        print(f"the freeze holds for {', '.join(sorted(tasksets))}")
        return 0
    commit = _git(ROOT, "rev-parse", "HEAD").stdout.strip()
    value = freeze_agent.freeze(config, tasksets, packages, commit)
    path.write_bytes((json.dumps(value, indent=2, sort_keys=True) + "\n").encode())
    print(f"written: {path.name} at {commit}; commit it through the security gate")
    return 0


if __name__ == "__main__":
    sys.exit(main())
