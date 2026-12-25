"""Reads the analysis plan, hashes it and checks that it is complete.

    python -m plan.planfile sha256     prints plan_sha256
    python -m plan.planfile check      lists unfilled fields and differences to the files; exit 1 if any

plan_sha256 is the SHA-256 of the plan in canonical form: the parsed YAML written again with sorted
keys, block style, no line wrapping and LF. Comments and layout do not count, every value does.
"""
import hashlib
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
PLAN_PATH = ROOT / "plan" / "analysis-plan-v1.yaml"
UNFILLED = "TO_FILL"


def load_plan(path=PLAN_PATH) -> dict:
    return yaml.safe_load(Path(path).read_text(encoding="utf-8"))


def canonical(plan: dict) -> bytes:
    text = yaml.safe_dump(
        plan, sort_keys=True, allow_unicode=True, default_flow_style=False, width=float("inf")
    )
    return text.encode("utf-8")


def plan_sha256(plan: dict) -> str:
    return hashlib.sha256(canonical(plan)).hexdigest()


def unfilled(value, path="") -> list[str]:
    """Paths of the fields that are empty or still start with TO_FILL."""
    if isinstance(value, dict):
        return [p for k, v in value.items() for p in unfilled(v, f"{path}.{k}" if path else str(k))]
    if isinstance(value, list):
        return [p for i, v in enumerate(value) for p in unfilled(v, f"{path}[{i}]")]
    if value is None or (isinstance(value, str) and (not value.strip() or value.startswith(UNFILLED))):
        return [path]
    return []


def planned_order(plan: dict, task_ids) -> list[str]:
    """The planned task order: ascending SHA-256 of "<order seed>/<task_id>"."""
    seed = plan["task_order"]["seed"]
    return sorted(task_ids, key=lambda t: hashlib.sha256(f"{seed}/{t}".encode()).hexdigest())


def file_sha256(path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def problems(plan: dict, taskset_dir=None) -> list[str]:
    """Why a measured suite may not run yet. Empty means it may."""
    from evals import prompting

    found = [f"unfilled field: {p}" for p in unfilled(plan)]
    for arm in prompting.ARMS:
        if plan["arms"][arm]["prompt_sha256"] != prompting.prompt_sha256(arm):
            found.append(f"prompt {arm} is not the one in the plan")
    taskset_dir = Path(taskset_dir or ROOT / plan["taskset"]["path"])
    sums = taskset_dir / "SHA256SUMS"
    if not sums.is_file():
        found.append("the task set has no SHA256SUMS")
        return found
    actual = file_sha256(sums)
    if plan["taskset"]["taskset_sha256"] != actual:
        found.append(f"taskset_sha256 of the files is {actual}")
    listed = {}
    for line in sums.read_text(encoding="utf-8").splitlines():
        digest, name = line.split(maxsplit=1)
        listed[name.lstrip("*")] = digest
    # labels.ndjson is checked by evals/grading.py, the only code that opens it.
    if listed.get("tasks.ndjson") != file_sha256(taskset_dir / "tasks.ndjson"):
        found.append("tasks.ndjson does not match SHA256SUMS")
    return found


def main(argv) -> int:
    if argv not in (["sha256"], ["check"]):
        print(__doc__, file=sys.stderr)
        return 2
    plan = load_plan()
    if argv == ["sha256"]:
        print(plan_sha256(plan))
        return 0
    found = problems(plan)
    print("\n".join(found) or "the plan is complete and matches the files")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
