"""Reads the analysis plan, hashes it, checks it and guards the scored splits.

    python -m b19_score.planfile sha256     prints plan_sha256
    python -m b19_score.planfile format     rewrites the file in canonical form (comments are lost)
    python -m b19_score.planfile check      lists unfilled fields and differences to the files; exit 1 if any

plan_sha256 is the SHA-256 of the plan in canonical form (the same form as Brief 16): the parsed YAML
written again with sorted keys, block style, no line wrapping and LF. Comments and layout do not count,
every value does. A duplicate key is an error.
The file itself is kept in canonical form, so plan_sha256 is also the SHA-256 of its bytes (tools/drill.py
relies on it).

`require_tag` is the guard "no tag, no score": call it before control_b or drift is opened by the scorer,
a monitor or a baseline. Building and hashing the bytes of those splits is not scoring.
"""

import hashlib
import subprocess
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
PLAN_REL = "plan/analysis-plan-v1.yaml"
TAG = "plan-b19-v1"
# Written once by b19_score.score; any of them means control_b and drift were scored.
RESULT_FILES = ("results/b19-control.ndjson", "results/b19-drift.ndjson", "results/detail/stream-detail-v1.ndjson")
UNFILLED = "TO_FILL"
FREE_SPLITS = ("reference", "control_a")
TAGGED_SPLITS = ("control_b", "drift")
MONITORS = ("data-drift", "prediction-drift", "accuracy")
DRIFT_TYPES = ("covariate_shift", "gradual_ramp", "broken_feature", "class_mix", "concept_swap", "unseen_class")
EXPECTATIONS = ("expected", "measured", "not_expected")
# Every module that decides an alarm. handler.py and demo.py are not detector code.
DETECTOR_FILES = tuple(f"b19_monitor/{name}.py" for name in (
    "__init__", "baselines", "canonical", "constants", "detectors", "monitor", "reference", "scorer"))
# The code that turns alarms into counts is fixed by the tag as well.
DETECTOR_FILES += tuple(f"b19_score/{name}.py" for name in ("delayed_labels", "offline", "score"))


class PlanError(RuntimeError):
    pass


class _UniqueKeyLoader(yaml.SafeLoader):
    pass


def _mapping(loader, node):
    seen = set()
    for key_node, _ in node.value:
        key = loader.construct_object(key_node, deep=True)
        if key in seen:
            raise PlanError(f"duplicate key in the plan: {key}")
        seen.add(key)
    return yaml.SafeLoader.construct_mapping(loader, node, deep=True)


_UniqueKeyLoader.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, _mapping)


def parse_plan(text: str) -> dict:
    plan = yaml.load(text, Loader=_UniqueKeyLoader)
    if not isinstance(plan, dict):
        raise PlanError("the plan is not a mapping")
    return plan


def load_plan(path=ROOT / PLAN_REL) -> dict:
    return parse_plan(Path(path).read_text(encoding="utf-8"))


def canonical(plan: dict) -> bytes:
    text = yaml.safe_dump(
        plan, sort_keys=True, allow_unicode=True, default_flow_style=False, width=float("inf")
    )
    return text.encode("utf-8")


def plan_sha256(plan: dict) -> str:
    return hashlib.sha256(canonical(plan)).hexdigest()


def unfilled(value, path="") -> list:
    """Paths of the fields that are empty or still start with TO_FILL."""
    if isinstance(value, dict):
        return [p for k, v in value.items() for p in unfilled(v, f"{path}.{k}" if path else str(k))]
    if isinstance(value, list):
        return [p for i, v in enumerate(value) for p in unfilled(v, f"{path}[{i}]")]
    if value is None or (isinstance(value, str) and (not value.strip() or value.startswith(UNFILLED))):
        return [path]
    return []


def file_sha256(path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def detector_sha256(files, root=ROOT) -> str:
    """SHA-256 of the lines "<file hash>  <path>", sorted by path."""
    lines = "".join(f"{file_sha256(Path(root) / name)}  {name}\n" for name in sorted(files))
    return hashlib.sha256(lines.encode("utf-8")).hexdigest()


def _get(plan, dotted):
    for key in dotted.split("."):
        plan = plan.get(key) if isinstance(plan, dict) else None
    return plan


def problems(plan: dict, root=ROOT) -> list:
    """Why control_b and drift may not be scored under this plan. Empty means they may (given the tag)."""
    root = Path(root)
    found = [f"unfilled field: {p}" for p in unfilled(plan)]
    path = root / PLAN_REL
    if path.is_file() and path.read_bytes() != canonical(load_plan(path)):
        found.append("the plan file is not in canonical form (command: format)")

    for drift_type in DRIFT_TYPES:
        for monitor in MONITORS:
            if _get(plan, f"expectation.{drift_type}.{monitor}") not in EXPECTATIONS:
                found.append(f"matrix cell missing or invalid: {drift_type} x {monitor}")

    taskset_dir = root / str(_get(plan, "taskset.path"))
    for field, path in (
        ("taskset.taskset_sha256", taskset_dir / "SHA256SUMS"),
        ("taskset.dgp_sha256", taskset_dir / "dgp.yaml"),
        ("scorer.artefact_sha256", root / "plan" / "standin-model-v1.json"),
        ("reference_sha256", root / "plan" / "reference-summary-v1.json"),
        ("thresholds_sha256", root / "plan" / "thresholds-v1.json"),
    ):
        if not path.is_file():
            found.append(f"file of {field} is missing: {path.relative_to(root).as_posix()}")
        elif _get(plan, field) != file_sha256(path):
            found.append(f"{field} of the file is {file_sha256(path)}")

    files = _get(plan, "detector_code.files")
    if not isinstance(files, list) or sorted(files) != sorted(DETECTOR_FILES):
        found.append("detector_code.files is not the list of detector modules")
    missing = [name for name in DETECTOR_FILES if not (root / name).is_file()]
    if missing:
        found.append("detector modules missing: " + ", ".join(missing))
    elif _get(plan, "detector_code.sha256") != detector_sha256(DETECTOR_FILES, root):
        found.append(f"detector_code.sha256 of the files is {detector_sha256(DETECTOR_FILES, root)}")

    dgp = taskset_dir / "dgp.yaml"
    if dgp.is_file():
        found += _size_problems(plan, yaml.safe_load(dgp.read_text(encoding="utf-8")))
    return found


def _size_problems(plan, dgp) -> list:
    """design.sizes must repeat the sizes of dgp.yaml: dgp.drift_types.<type>.size."""
    found = []
    for drift_type in DRIFT_TYPES:
        planned = _get(plan, f"design.sizes.{drift_type}")
        actual = _get(dgp, f"drift_types.{drift_type}.size")
        if actual is None or planned != actual:
            found.append(f"design.sizes.{drift_type} differs from dgp.yaml ({actual})")
    return found


def _git(root, *args) -> bytes:
    done = subprocess.run(["git", "-C", str(root), *args], capture_output=True)
    if done.returncode != 0:
        raise PlanError(f"git {args[0]} failed: {done.stderr.decode('utf-8', 'replace').strip()}")
    return done.stdout


def require_tag(split: str = "drift", *, verify=False, root=ROOT):
    """Raise PlanError unless `split` may be scored now; return plan_sha256 (None for a free split).

    For control_b and drift: the tag is annotated, its commit is an ancestor of HEAD, its message carries
    plan_sha256=<hash>, the plan in the tag hashes like the plan on disk, `problems` is empty and none of
    RESULT_FILES exists. `verify=True` is the repeat mode: results may exist, and the caller
    compares with them and writes nothing.
    """
    if split in FREE_SPLITS:
        return None
    if split not in TAGGED_SPLITS:
        raise PlanError(f"unknown split: {split}")
    root = Path(root)
    if not verify and any((root / name).exists() for name in RESULT_FILES):
        raise PlanError("result files exist already; a scored split is not scored again")
    ref = f"refs/tags/{TAG}"
    if _git(root, "cat-file", "-t", ref).strip() != b"tag":
        raise PlanError(f"{TAG} is not an annotated tag")
    commit = _git(root, "rev-parse", f"{ref}^{{commit}}").decode("ascii").strip()
    _git(root, "merge-base", "--is-ancestor", commit, "HEAD")

    plan = load_plan(root / PLAN_REL)
    digest = plan_sha256(plan)
    prefix = _git(root, "rev-parse", "--show-prefix").decode("utf-8").strip()
    tagged = parse_plan(_git(root, "show", f"{commit}:{prefix}{PLAN_REL}").decode("utf-8"))
    if plan_sha256(tagged) != digest:
        raise PlanError("the plan on disk is not the tagged plan")
    message = _git(root, "cat-file", "tag", ref).decode("utf-8", "replace")
    if f"plan_sha256={digest}" not in message:
        raise PlanError("the tag message does not carry the hash of the plan")
    found = problems(plan, root)
    if found:
        raise PlanError("the plan does not match the files: " + "; ".join(found))
    return digest


def main(argv) -> int:
    if argv not in (["sha256"], ["check"], ["format"]):
        print(__doc__, file=sys.stderr)
        return 2
    try:
        plan = load_plan()
    except PlanError as error:
        print(error)
        return 1
    if argv == ["format"]:
        (ROOT / PLAN_REL).write_bytes(canonical(plan))
        return 0
    if argv == ["sha256"]:
        print(plan_sha256(plan))
        return 0
    found = problems(plan)
    print("\n".join(found) or "the plan is complete and matches the files")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
