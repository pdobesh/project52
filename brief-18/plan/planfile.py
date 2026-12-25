"""Reads the analysis plan of Brief 18, hashes it and checks that it is complete.

    python -m plan.planfile sha256     prints plan_sha256
    python -m plan.planfile check      lists unfilled fields and differences to the files; exit 1 if any
    python -m plan.planfile write      rewrites plan/plan.sha256

plan_sha256 is the SHA-256 of the plan in the canonical form that Brief 16 uses: the parsed YAML written
again with sorted keys, block style, no line wrapping and LF. Comments and layout do not count.
"""
import datetime
import hashlib
import json
import math
import re
import sys
from pathlib import Path

import yaml

from b18_decide.canon import plan_canonical_bytes as canonical  # noqa: F401
from b18_decide.canon import plan_sha256

ROOT = Path(__file__).resolve().parents[1]
PLAN_PATH = ROOT / "plan" / "analysis-plan-v1.yaml"
HASH_PATH = ROOT / "plan" / "plan.sha256"
UNFILLED = "TO_FILL"
_HEX = re.compile(r"[0-9a-f]{64}")


class _Loader(yaml.SafeLoader):
    """SafeLoader that refuses what would make the hash ambiguous."""

    def compose_node(self, parent, index):
        event = self.peek_event()
        if isinstance(event, yaml.AliasEvent) or getattr(event, "anchor", None):
            raise ValueError("anchors and aliases are not allowed in the plan")
        return super().compose_node(parent, index)

    def construct_mapping(self, node, deep=False):
        keys = [self.construct_object(key, deep=True) for key, _ in node.value]
        if any(not isinstance(key, str) for key in keys):
            raise ValueError("a key is not text")
        repeated = {key for key in keys if keys.count(key) > 1}
        if repeated:
            raise ValueError(f"repeated key: {sorted(repeated)}")
        return super().construct_mapping(node, deep)


def _refuse(value, path=""):
    if isinstance(value, dict):
        for key, item in value.items():
            where = f"{path}.{key}" if path else key
            # An unquoted hash that has only digits is read as a number.
            if key.endswith(("sha256", "_hash")) and not isinstance(item, str):
                raise ValueError(f"{where}: a hash must be quoted text")
            _refuse(item, where)
    elif isinstance(value, list):
        for number, item in enumerate(value):
            _refuse(item, f"{path}[{number}]")
    elif isinstance(value, datetime.date):
        raise ValueError(f"{path}: a date must be quoted text")
    elif isinstance(value, float) and not math.isfinite(value):
        raise ValueError(f"{path}: not a finite number")


def parse(text: str) -> dict:
    plan = yaml.load(text, Loader=_Loader)  # noqa: S506 - a SafeLoader
    if not isinstance(plan, dict):
        raise ValueError("the plan is not a mapping")
    _refuse(plan)
    return plan


def load_plan(path=PLAN_PATH) -> dict:
    return parse(Path(path).read_text(encoding="utf-8"))


def unfilled(value, path="") -> list[str]:
    """Paths of the fields that are empty or still start with TO_FILL."""
    if isinstance(value, dict):
        return [p for k, v in value.items() for p in unfilled(v, f"{path}.{k}" if path else k)]
    if isinstance(value, list):
        return [p for i, v in enumerate(value) for p in unfilled(v, f"{path}[{i}]")]
    if value is None or (isinstance(value, str) and (not value.strip() or value.startswith(UNFILLED))):
        return [path]
    return []


def file_sha256(path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def live_values() -> tuple[dict, list[str]]:
    """The hashes that evals/ has now, and the settings there that still wait for the owner."""
    from b18_live import request

    config = request.load_config()
    hashes = {"prompt_sha256": request.prompt_sha256(), "config_hash": request.config_hash(config)}
    return hashes, config["awaiting_owner"]


def problems(plan: dict, root=ROOT, live=None) -> list[str]:
    """Why the plan may not be tagged yet. Empty means it may."""
    root = Path(root)
    expected, awaiting = live or live_values()
    found = [f"unfilled field: {path}" for path in unfilled(plan)]
    sets = plan["tasksets"]
    hashes = {
        "tasksets.main.taskset_sha256": sets["main"]["taskset_sha256"],
        "tasksets.main.holdout_labels_sha256": sets["main"]["holdout_labels_sha256"],
        "tasksets.llm.taskset_sha256": sets["llm"]["taskset_sha256"],
        "tasksets.golden_ids.sha256": sets["golden_ids"]["sha256"],
        "llm.prompt_sha256": plan["llm"]["prompt_sha256"],
        "llm.config_hash": plan["llm"]["config_hash"],
    }
    for name, value in hashes.items():
        if not value.startswith(UNFILLED) and not _HEX.fullmatch(value):
            found.append(f"{name} is not a SHA-256")
    for name, value in expected.items():
        if plan["llm"][name] != value:
            found.append(f"llm.{name} differs from evals/")
    found += [f"waits for the owner in evals/: {name}" for name in awaiting]
    for name in ("main", "llm"):
        sums = root / sets[name]["path"] / "SHA256SUMS"
        if not sums.is_file():
            found.append(f"tasksets.{name}: no SHA256SUMS")
        elif file_sha256(sums) != sets[name]["taskset_sha256"]:
            found.append(f"tasksets.{name}: sha256 differs from SHA256SUMS")
    found += _manifest_problems(root, sets["main"])
    golden = root / sets["golden_ids"]["path"]
    if not golden.is_file():
        found.append("tasksets.golden_ids: no file")
    else:
        if file_sha256(golden) != sets["golden_ids"]["sha256"]:
            found.append("tasksets.golden_ids: sha256 differs from the file")
        ids = golden.read_text(encoding="utf-8").split()
        if len(ids) != sets["golden_ids"]["n"] or len(set(ids)) != len(ids):
            found.append("tasksets.golden_ids: wrong number of IDs")
    return found


def _manifest_problems(root: Path, main: dict) -> list[str]:
    path = root / main["path"] / "manifest.json"
    if not path.is_file():
        return ["tasksets.main: no manifest.json"]
    actual = json.loads(path.read_text(encoding="utf-8")).get("holdout_labels_sha256")
    if actual is None:
        return ["tasksets.main: the manifest has no holdout_labels_sha256 yet"]
    if actual != main["holdout_labels_sha256"]:
        return ["tasksets.main: holdout_labels_sha256 differs from the manifest"]
    return []


def main(argv) -> int:
    if argv not in (["sha256"], ["check"], ["write"]):
        print(__doc__, file=sys.stderr)
        return 2
    plan = load_plan()
    if argv == ["sha256"]:
        print(plan_sha256(plan))
        return 0
    if argv == ["write"]:
        HASH_PATH.write_text(plan_sha256(plan) + "\n", encoding="utf-8", newline="\n")
        return 0
    found = problems(plan)
    if HASH_PATH.read_text(encoding="utf-8").strip() != plan_sha256(plan):
        found.append("plan/plan.sha256 is stale")
    print("\n".join(found) or "the plan is complete and matches the files")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
