"""Reads the analysis plan of Brief 20, hashes it and lists what is not filled.

    python tools/plan_hash.py sha256 [--plan PATH]    prints plan_sha256
    python tools/plan_hash.py check  [--plan PATH]    unfilled fields; exit 1 if any
    python tools/plan_hash.py code                    prints the code hashes of the files
    python tools/plan_hash.py fill   [--plan PATH]    writes them into the code block, before the tag only

plan_sha256 is computed as in brief-16/plan/planfile.py: the parsed YAML written again with yaml.safe_dump,
sorted keys, block style, no line wrapping, UTF-8. Comments and layout do not count, every value does.
On top of that a fraction, a date or a repeated key is an error.
"""

from __future__ import annotations

import argparse
import hashlib
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
PLAN_PATH = ROOT / "plan" / "analysis-plan-v1.yaml"
UNFILLED = "TO_FILL"

# What the main measurement (tools/run_verifier.py) runs or reads besides the layer, the grader and the runner.
MEASUREMENT_FILES = (
    "tools/run_verifier.py", "tools/plan_hash.py",
    "b20_exec/__init__.py", "b20_exec/allowlist.py", "b20_exec/canon.py", "b20_exec/local.py",
    "b20_exec/manifest.py", "b20_exec/response_check.py",
    "b20_traps/__init__.py", "b20_traps/csvout.py", "b20_traps/family.py", "b20_traps/mutate.py",
    "contracts/sandbox-run-v1.schema.json", "mutants/edits-v1.json",
)
FAMILY_FILES = ("reference.py", "naive.py", "contract*.json", "mutation.json")


class PlanError(ValueError):
    pass


class _Loader(yaml.SafeLoader):
    pass


def _mapping(loader, node, deep=False):
    keys = [loader.construct_object(k, deep=True) for k, _ in node.value]
    if len(keys) != len(set(map(str, keys))):
        raise PlanError(f"repeated key near line {node.start_mark.line + 1}")
    return yaml.SafeLoader.construct_mapping(loader, node, deep)


_Loader.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, _mapping)


def _check(value, path):
    if isinstance(value, dict):
        for key, item in value.items():
            _check(item, f"{path}.{key}" if path else str(key))
    elif isinstance(value, list):
        for i, item in enumerate(value):
            _check(item, f"{path}[{i}]")
    elif value is not None and not isinstance(value, (str, int, bool)):
        raise PlanError(f"{path}: {type(value).__name__} is not allowed, write it as a string")


def parse_plan(text: str) -> dict:
    plan = yaml.load(text, Loader=_Loader)
    if not isinstance(plan, dict):
        raise PlanError("the plan is not a mapping")
    _check(plan, "")
    return plan


def load_plan(path=PLAN_PATH) -> dict:
    return parse_plan(Path(path).read_text(encoding="utf-8"))


def canonical(plan: dict) -> bytes:
    text = yaml.safe_dump(
        plan, sort_keys=True, allow_unicode=True, default_flow_style=False, width=float("inf")
    )
    return text.encode("utf-8")


def plan_sha256(plan: dict) -> str:
    return hashlib.sha256(canonical(plan)).hexdigest()


def unfilled(value, path="") -> list[str]:
    """Paths of the fields that still start with TO_FILL. A null is a value of this plan."""
    if isinstance(value, dict):
        return [p for k, v in value.items() for p in unfilled(v, f"{path}.{k}" if path else str(k))]
    if isinstance(value, list):
        return [p for i, v in enumerate(value) for p in unfilled(v, f"{path}[{i}]")]
    return [path] if isinstance(value, str) and value.startswith(UNFILLED) else []


def tree_sha256(files, root=ROOT) -> str:
    """SHA-256 of the sorted lines "<sha256>  <path>" (LF), as in SHA256SUMS."""
    lines = sorted(
        (Path(f).resolve().relative_to(Path(root).resolve()).as_posix(),
         hashlib.sha256(Path(f).read_bytes()).hexdigest())
        for f in files
    )
    return hashlib.sha256("".join(f"{h}  {p}\n" for p, h in lines).encode("utf-8")).hexdigest()


def code_files(root=ROOT) -> dict[str, list[Path]]:
    """Which files each tree hash of the plan covers."""
    root = Path(root)
    verifier = [p for p in (root / "b20_verify").rglob("*")
                if p.is_file() and "__pycache__" not in p.parts and p.name != "VERIFIER_LOCK.json"]
    families = sorted(p for pattern in FAMILY_FILES for p in (root / "traps").glob(f"*/{pattern}"))
    return {
        "verifier_tree_sha256": verifier + [root / "b20_exec" / "relations.py",
                                            root / "b20_exec" / "contract.py"],
        "measurement_tree_sha256": [root / name for name in MEASUREMENT_FILES] + families,
        "grader_tree_sha256": sorted((root / "b20_grade").glob("*.py")),
        "runner_tree_sha256": [root / "sandbox" / "runner.py", root / "sandbox" / "b20_rt.py"],
        "analysis_contract_schema_sha256": root / "contracts" / "analysis-contract-v1.schema.json",
        "executor_contract_sha256": root / "sandbox" / "executor-contract-v1.md",
    }


def code_hashes(root=ROOT) -> dict[str, str]:
    """The `code` block of the plan from the files. A missing file is an error."""
    out = {}
    for name, files in code_files(root).items():
        if isinstance(files, Path):
            out[name] = hashlib.sha256(files.read_bytes()).hexdigest()
        else:
            if name == "verifier_tree_sha256" and len(files) < 3:
                raise PlanError("b20_verify has no files")
            if name == "measurement_tree_sha256" and len(files) == len(MEASUREMENT_FILES):
                raise PlanError("traps has no family programs")
            out[name] = tree_sha256(files, root)
    return out


def fill(path=PLAN_PATH, root=ROOT) -> dict[str, str]:
    """Rewrite the lines of the `code` block; every other line, comments too, stays."""
    path = Path(path)
    lines = path.read_text(encoding="utf-8").split("\n")
    if lines.count("code:") != 1:
        raise PlanError("the plan needs one `code:` line")
    start = end = lines.index("code:") + 1
    while end < len(lines) and lines[end].startswith("  "):
        end += 1
    values = code_hashes(root)
    lines[start:end] = [f"  {name}: {value}" for name, value in values.items()]
    text = "\n".join(lines)
    if parse_plan(text).get("code") != values:
        raise PlanError("the code block could not be written")
    path.write_bytes(text.encode("utf-8"))
    return values


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("command", choices=["sha256", "check", "code", "fill"])
    parser.add_argument("--plan", type=Path, default=PLAN_PATH)
    args = parser.parse_args(argv)
    if args.command in ("code", "fill"):
        values = code_hashes() if args.command == "code" else fill(args.plan)
        for name, value in values.items():
            print(f"{name}: {value}")
        return 0
    plan = load_plan(args.plan)
    if args.command == "sha256":
        print(plan_sha256(plan))
        return 0
    found = unfilled(plan)
    print("\n".join(f"unfilled field: {p}" for p in found) or "the plan is complete")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
