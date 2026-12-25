"""Reads the release plan, hashes it and checks that it is complete.

    python plan/planfile.py sha256     prints plan_sha256
    python plan/planfile.py check      lists what blocks a live run; exit 1 if anything does

The plan file is written in the JSON subset of YAML, so the standard library can read it.
plan_sha256 is the SHA-256 of the parsed plan written again with sorted keys and one LF.
"""
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PLAN_PATH = ROOT / "plan" / "release-plan-v1.yaml"
UNFILLED = "TO_FILL"


def _no_duplicates(pairs):
    keys = [key for key, _ in pairs]
    if len(set(keys)) != len(keys):
        raise ValueError("the plan has a key twice")
    return dict(pairs)


def load_plan(path=PLAN_PATH) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"), object_pairs_hook=_no_duplicates)


def canonical(plan: dict) -> bytes:
    text = json.dumps(plan, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)
    return (text + "\n").encode("utf-8")


def plan_sha256(plan: dict) -> str:
    return hashlib.sha256(canonical(plan)).hexdigest()


def unfilled(value, path="") -> list[str]:
    """Paths of the fields that are empty or still start with TO_FILL."""
    if isinstance(value, dict):
        return [p for k, v in value.items() for p in unfilled(v, f"{path}.{k}" if path else k)]
    if isinstance(value, list):
        return [p for i, v in enumerate(value) for p in unfilled(v, f"{path}[{i}]")]
    if value is None or (isinstance(value, str) and (not value.strip() or value.startswith(UNFILLED))):
        return [path]
    return []


def planned_order(plan: dict, task_ids) -> list[str]:
    """Ascending SHA-256 of "<order seed>/<task_id>"."""
    seed = plan["nova_lite"]["task_order_seed"]
    return sorted(task_ids, key=lambda t: hashlib.sha256(f"{seed}/{t}".encode()).hexdigest())


def problems(plan: dict, taskset_dir=None, taskset_id="triage-llm-v1", root=ROOT) -> list[str]:
    """Why a live suite may not run yet. Empty means it may."""
    found = [f"unfilled field: {p}" for p in unfilled(plan)]
    rules = Path(root) / plan["rules"]["path"]
    if hashlib.sha256(rules.read_bytes()).hexdigest() != plan["rules"]["sha256"]:
        found.append("rules file differs from the plan")
    if taskset_dir is not None:
        sums = Path(taskset_dir) / "SHA256SUMS"
        if not sums.is_file():
            found.append("task set is missing")
        elif hashlib.sha256(sums.read_bytes()).hexdigest() != plan["tasksets"][taskset_id]["taskset_sha256"]:
            found.append("task set differs from the plan")
    return found


def main(argv) -> int:
    if argv == ["sha256"]:
        print(plan_sha256(load_plan()))
        return 0
    if argv == ["check"]:
        found = problems(load_plan())
        print("\n".join(found) if found else "complete")
        return 1 if found else 0
    print("usage: planfile.py sha256|check", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
