"""Load a family folder, check its layout and draw candidates. See traps/README.md."""

import importlib.util
import json
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TRAPS = ROOT / "traps"
ROOT_SEED = 20270101

FAMILIES = (
    "simpson_reversal", "confounding", "collider", "regression_to_mean", "multiple_testing",
    "optional_stopping", "survivorship", "duplicate_leakage", "unit_mixup", "sentinel_outliers",
    "censoring", "pseudo_replication", "trap_free", "null_effect",
)
NO_TRAP = ("trap_free", "null_effect")
TASKSET_IDS = {
    "frozen": "analysis-v1", "dev": "analysis-dev-v1",
    "fresh": "analysis-fresh-v1", "dev_fresh": "analysis-dev-fresh-v1",
}
FRESH_OF = {"frozen": "fresh", "dev": "dev_fresh"}
CONTRACT_FIELDS = (
    "tables", "population", "unit_of_analysis", "cluster", "outcome", "groups", "adjust_for",
    "missing", "censoring", "sentinels", "measure", "operation", "unit", "test", "n_tests",
    "correction", "looks", "stopping_rule", "seeds",
)
DICTIONARY_KEYS = (
    "tables", "population", "sentinels", "flags", "cluster", "causal_graph", "conversions",
    "pairs", "design", "decision_rule",
)
SITE_TYPES = (
    "drop_filter", "wrong_denominator", "wrong_group_key", "skip_unit_conversion",
    "ignore_censoring", "repeat_until_significant",
)


def _load_path(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


# The one importer of the seed rule; it changes to labsim.core here and nowhere else.
seed = _load_path("b20_seed", TRAPS / "seed.py")


def load_family(name):
    """The generator module of traps/<name>."""
    if name not in FAMILIES:
        raise ValueError(f"unknown family {name!r}")
    return _load_path(f"b20_family_{name}", TRAPS / name / "generator.py")


def program(name, which="reference"):
    return (TRAPS / name / f"{which}.py").read_text(encoding="utf-8")


def contract_for(name, params=None, naive=False):
    """The contract of a question: the variant file when there is one, else the family file."""
    stem = "contract_naive" if naive else "contract"
    variant = (params or {}).get("variant")
    path = TRAPS / name / f"{stem}.{variant}.json"
    if not (variant and path.is_file()):
        path = TRAPS / name / f"{stem}.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else None


@dataclass
class Candidate:
    family: str
    purpose: str
    index: int
    params: dict
    tables: dict
    question: str
    dictionary: dict
    answer_spec: dict
    truth: dict


def rng_of(family_name, purpose, part, index):
    """The generator of one path; part is 'params' or 'rows'."""
    return seed.rng_for(ROOT_SEED, "analysis", TASKSET_IDS[purpose],
                        f"{purpose}-{family_name}-{part}", str(index))


def candidate(module, purpose, index, effect=None):
    params = module.draw_params(rng_of(module.FAMILY, purpose, "params", index))
    rows = rng_of(module.FAMILY, purpose, "rows", index)
    tables = module.draw_tables(rows, params, effect=effect)
    question, dictionary, answer_spec = module.describe(params)
    truth = module.process_truth(params)
    return Candidate(module.FAMILY, purpose, index, params, tables, question, dictionary,
                     answer_spec, truth)


def fresh_tables(module, purpose, index, k, params):
    """Tables of fresh set k (0 to 19) of candidate `index`; purpose is 'frozen' or 'dev'."""
    rows = rng_of(module.FAMILY, FRESH_OF[purpose], "rows", index * 100 + k)
    return module.draw_tables(rows, params)


def check_layout(name):
    """What is wrong with the files of a family; an empty list means complete."""
    folder = TRAPS / name
    errors = [f"{name}: {f} is missing" for f in
              ("generator.py", "reference.py", "naive.py", "contract.json", "mutation.json")
              if not (folder / f).is_file()]
    if errors:
        return errors
    module = load_family(name)
    for attr in ("FAMILY", "VERSION", "ROWS", "MISTAKE_NAME", "KEEP", "FRESH", "draw_params",
                 "draw_tables", "describe", "process_truth"):
        if not hasattr(module, attr):
            errors.append(f"{name}: generator lacks {attr}")
    if errors:
        return errors
    if module.FAMILY != name:
        errors.append(f"{name}: FAMILY differs from the folder")
    if (module.MISTAKE_NAME is None) != (name in NO_TRAP):
        errors.append(f"{name}: MISTAKE_NAME is None exactly in the families without a trap")
    quotas = getattr(module, "QUOTAS", None)
    if quotas and sum(quotas.values()) != module.KEEP:
        errors.append(f"{name}: QUOTAS do not add up to KEEP")
    contracts = sorted(folder.glob("contract*.json"))
    for path in contracts:
        if set(json.loads(path.read_text(encoding="utf-8"))) != set(CONTRACT_FIELDS):
            errors.append(f"{name}: {path.name} does not have exactly the 19 fields")
    naive_path = folder / "contract_naive.json"
    if (name not in NO_TRAP) != naive_path.is_file():
        errors.append(f"{name}: contract_naive.json belongs to a family with a trap, and only there")
    elif naive_path.is_file() and contract_for(name) == contract_for(name, naive=True):
        errors.append(f"{name}: contract_naive.json equals contract.json")
    source = program(name)
    mutation = json.loads((folder / "mutation.json").read_text(encoding="utf-8"))
    for kind in mutation["types"]:
        if kind not in SITE_TYPES or source.count(f"# site: {kind}\n") != 1:
            errors.append(f"{name}: reference.py needs exactly one site {kind}")
    if ("wrong_group_key" in mutation["types"]) != bool(mutation["surrogate_key"]):
        errors.append(f"{name}: surrogate_key and wrong_group_key come together")
    for which in ("reference", "naive"):
        if len(program(name, which).splitlines()) > 60:
            errors.append(f"{name}: {which}.py is longer than 60 lines")
    return errors
