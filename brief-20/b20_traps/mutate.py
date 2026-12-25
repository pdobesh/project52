"""Mutants: wrong analyses made from the family programs by a fixed list of edits (steps 10 and 12).

    python -m b20_traps.mutate build [--check]                     write or verify mutants/<family>/<type>.py
    python -m b20_traps.mutate run --set DIR [--fresh DIR] [--out FILE] [--jobs N]
    python -m b20_traps.mutate summary --set DIR --results FILE

After `build`, run `python -m b20_exec.allowlist --write`. Only committed programs run, on the `local`
backend. This module never starts the verification layer, so no mutant is kept or thrown away for
what that layer says about it.
"""

from __future__ import annotations

import argparse
import ast
import hashlib
import json
import re
import sys
from collections import Counter
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

from b20_exec import canon

ROOT = Path(__file__).resolve().parents[1]
EDITS = ROOT / "mutants" / "edits-v1.json"
TRAPS = ROOT / "traps"
MUTANTS = ROOT / "mutants"
RESULTS = ROOT / "results" / "detail"
NAMED = "named_mistake"
SLOTS = 3
DEV_TASKSET = "analysis-dev-v1"
ROW_FIELDS = ("taskset_sha256", "edits_sha256", "task_id", "slot", "attempt_no", "type", "status",
              "discard_reason", "exit_status", "outcome", "trial_no", "code_sha256",
              "contract_sha256", "exec_id", "same_result_as")


class MutantError(Exception):
    """A site, a file or a run that must be repaired; never a discarded mutant."""


def load_edits(path: Path = EDITS) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def edit_types(dev: bool = False) -> list[str]:
    """The edit types in their fixed order; on `dev` only those that tuning may see."""
    return [t["type"] for t in load_edits()["types"] if t["type"] != NAMED and (t["dev"] or not dev)]


# --- edits -------------------------------------------------------------------

def _site(source: str, kind: str):
    """(lines, statement) for the one statement after `# site: <kind>`."""
    if not source.isascii() or "\r" in source:
        raise MutantError("a program must be ASCII with LF line ends")
    lines = source.split("\n")
    marks = [i for i, line in enumerate(lines) if line.strip() == f"# site: {kind}"]
    if len(marks) != 1:
        raise MutantError(f"{kind}: {len(marks)} markers, one is needed")
    tree = ast.parse(source)
    after = [n for n in ast.walk(tree) if isinstance(n, ast.stmt) and n.lineno > marks[0] + 1]
    if not after:
        raise MutantError(f"{kind}: no statement after the marker")
    node = min(after, key=lambda n: (n.lineno, n.col_offset))
    between = lines[marks[0] + 1:node.lineno - 1]
    if any(line.strip() and not line.strip().startswith("#") for line in between):
        raise MutantError(f"{kind}: the marker does not stand before its statement")
    rest = lines[node.end_lineno - 1][node.end_col_offset:].strip()
    if lines[node.lineno - 1][:node.col_offset].strip() or (rest and not rest.startswith("#")):
        raise MutantError(f"{kind}: the statement shares its line")
    return lines, tree, node


def _names(node):
    if isinstance(node, ast.Tuple) and all(isinstance(e, ast.Name) for e in node.elts):
        return tuple(e.id for e in node.elts)
    return (node.id,) if isinstance(node, ast.Name) else ()


def _require(ok: bool, kind: str):
    if not ok:
        raise MutantError(f"{kind}: the statement does not have the prescribed shape")


def _target(node, kind):
    _require(isinstance(node, ast.Assign) and len(node.targets) == 1, kind)
    return node.targets[0]


def apply_edit(source: str, kind: str, *, surrogate: dict | None = None,
               alpha: float | None = None) -> str:
    """The program with the marked statement changed; every other byte stays."""
    lines, tree, node = _site(source, kind)
    indent = lines[node.lineno - 1][:node.col_offset]
    target = _target(node, kind)
    value = node.value
    if kind == "drop_filter":
        _require(isinstance(value, ast.Call) and ast.unparse(value.func) == "b20_rt.drop"
                 and len(value.args) == 3 and ast.dump(value.args[0]) ==
                 ast.dump(ast.Name(id=ast.unparse(target), ctx=ast.Load())), kind)
        new = []
    elif kind == "skip_unit_conversion":
        _require(isinstance(target, ast.Subscript) and isinstance(value, ast.BinOp)
                 and isinstance(value.op, (ast.Mult, ast.Div))
                 and ast.unparse(value.left) == ast.unparse(target), kind)
        new = []
    elif kind == "wrong_denominator":
        _require(_names(target) == ("DENOM",), kind)
        _require(any(isinstance(s, ast.Assign) and _names(s.targets[0]) == ("ROWS_ALL",)
                     and isinstance(s.value, ast.Call) and ast.unparse(s.value.func) == "len"
                     and s.lineno < node.lineno for s in tree.body), kind)
        new = ["DENOM = ROWS_ALL"]
    elif kind == "wrong_group_key":
        _require(_names(target) == ("GROUP_KEY", "GROUP_A", "GROUP_B"), kind)
        _require(bool(surrogate), kind)
        column = surrogate["column"].rsplit(".", 1)[-1]
        literals = ", ".join(json.dumps(v) if isinstance(v, str) else repr(v)
                             for v in (column, surrogate["a"], surrogate["b"]))
        new = [f"GROUP_KEY, GROUP_A, GROUP_B = {literals}"]
    elif kind == "ignore_censoring":
        _require(_names(target) == ("EVENT",), kind)
        new = [f"EVENT = ({ast.get_source_segment(source, value)}) | True"]
    elif kind == "repeat_until_significant":
        _require(_names(target) == ("STAT", "P") and isinstance(value, ast.Call)
                 and ast.unparse(value.func) == "run_test" and len(value.args) == 1
                 and isinstance(value.args[0], ast.Name) and not value.keywords, kind)
        _require(alpha is not None, kind)
        frame = value.args[0].id
        new = ["for _share in range(1, 21):",
               "    try:",
               f"        STAT, P = run_test({frame}.iloc[:-(-len({frame}) * _share // 20)])",
               "    except ValueError:  # too few rows for the test: look again later",
               "        continue",
               f"    if P < {float(alpha)!r}:",
               "        break"]
    else:
        raise MutantError(f"unknown type {kind}")
    start, end = node.lineno - 1, node.end_lineno
    out = "\n".join(lines[:start] + [indent + line for line in new] + lines[end:])
    try:
        compile(out, "<mutant>", "exec")
    except SyntaxError:  # the removed statement was the only one of its block
        out = "\n".join(lines[:start] + [indent + "pass"] + lines[end:])
        compile(out, "<mutant>", "exec")
    if out == source:
        raise MutantError(f"{kind}: the edit changes nothing")
    return out


# --- the families ------------------------------------------------------------

def _json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def family_names(traps: Path = TRAPS) -> list[str]:
    return sorted(p.parent.name for p in traps.glob("*/mutation.json"))


def applicable(spec: dict, dev: bool = False) -> list[str]:
    """Edit types of one family, in the fixed order, without the one that equals the named mistake."""
    unknown = set(spec["types"]) - set(edit_types())
    if unknown:
        raise MutantError(f"unknown types in mutation.json: {sorted(unknown)}")
    return [t for t in edit_types(dev)
            if t in spec["types"] and t != spec.get("equals_named_mistake")]


def mutant_codes(family: str, traps: Path = TRAPS) -> dict[str, str]:
    """{type: program} for every applicable type of one family."""
    spec = _json(traps / family / "mutation.json")
    source = (traps / family / "reference.py").read_text(encoding="utf-8")
    codes = {}
    for kind in applicable(spec):
        alpha = None
        if kind == "repeat_until_significant":
            alpha = _json(traps / family / "contract.json")["test"]["alpha"]
        try:
            codes[kind] = apply_edit(source, kind, surrogate=spec.get("surrogate_key"), alpha=alpha)
        except MutantError as error:
            raise MutantError(f"{family}: {error}") from None
    return codes


def contract_of(family: str, variant: str | None, named: bool, traps: Path = TRAPS) -> dict:
    """An edit carries the correct contract; the named mistake carries its own wrong one."""
    stem = "contract_naive" if named else "contract"
    path = traps / family / f"{stem}.{variant}.json"
    if not (variant and path.is_file()):
        path = traps / family / f"{stem}.json"
    return _json(path)


def build(check: bool = False, traps: Path = TRAPS, out: Path = MUTANTS) -> list[str]:
    """Write the mutant programs, or with `check` list the files that differ."""
    wanted = {out / family / f"{kind}.py": code.encode("utf-8")
              for family in family_names(traps)
              for kind, code in mutant_codes(family, traps).items()}
    present = set(out.glob("*/*.py"))
    differ = sorted(str(p.relative_to(out)).replace("\\", "/") for p in set(wanted) | present
                    if p not in wanted or not p.is_file() or p.read_bytes() != wanted[p])
    if not check:
        for path in present - set(wanted):
            path.unlink()
        for path, data in wanted.items():
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
    return differ


# --- one question ------------------------------------------------------------

def plan_of(family_index: int, types: list[str], named: bool):
    """(slots of edits, their queue): the k-th question of a family starts at k mod len(types)."""
    start = family_index % len(types) if types else 0
    first = 2 if named else 1
    return list(range(first, SLOTS + 1)), types[start:] + types[:start]


def run_question(job: dict, runner, fresh_runner=None) -> list[dict]:
    """All attempts of one question, as evidence rows.

    `job` holds `task`, `label`, `tables` {name: CSV text}, `variant`, `family_index`,
    `taskset_sha256`, `edits_sha256`, `dev` and, for the rate families, `fresh_labels`.
    `InfraError` and `ContractError` of the grader pass through: nothing is recorded then.
    """
    from b20_grade.grade import grade

    task, label = job["task"], job["label"]
    family, question_id = label["family"], task["task_id"]
    traps = Path(job.get("traps") or TRAPS)
    mutants = Path(job.get("mutants") or MUTANTS)
    named = label.get("mistake_name") is not None
    types = applicable(_json(traps / family / "mutation.json"), job["dev"])
    slots, queue = plan_of(job["family_index"], types, named)
    rows, seen, counted = [], {}, 0

    def attempt(slot, number, kind):
        nonlocal counted
        path = (traps / family / "naive.py") if kind == NAMED else (mutants / family / f"{kind}.py")
        if not path.is_file():
            raise MutantError(f"{family}: {path.name} is missing; run build")
        code = path.read_bytes().decode("utf-8")
        contract = contract_of(family, job.get("variant"), kind == NAMED, traps)
        execution = runner(code, job["tables"], contract, question_id,
                           Path(task["tables"][0]["path"]).parent.name)
        digest = hashlib.sha256(code.encode("utf-8")).hexdigest()
        graded = grade(task, label, {"question_id": question_id, "code": code,
                                     "code_sha256": digest, "model_id": None},
                       execution, fresh_runner=fresh_runner, fresh_labels=job.get("fresh_labels"))
        if graded.reason == "not_computed":
            raise MutantError(f"{family} {kind}: the program does not compute its answer")
        reason = None
        if execution["exit_status"] != "ok":
            reason = "not_run"
        elif graded.outcome == "no_answer":
            reason = "no_answer"
        elif graded.outcome == "correct":
            reason = "graded_correct"
        same = None
        if execution["exit_status"] == "ok":
            result = canon.result_vars_sha256(execution["result_vars"])
            same = seen.get(result)
            seen.setdefault(result, kind)
        counted += reason is None
        rows.append(dict(zip(ROW_FIELDS, (
            job["taskset_sha256"], job["edits_sha256"], question_id, slot, number, kind,
            "discarded" if reason else "counted", reason, execution["exit_status"], graded.outcome,
            None if reason else counted, digest, execution.get("contract_sha256"),
            execution.get("exec_id"), same))))
        return reason is None

    if named:
        attempt(1, 1, NAMED)  # never replaced
    queue = list(queue)
    for slot in slots:
        number = 0
        while queue:
            number += 1
            if attempt(slot, number, queue.pop(0)):
                break
    return rows


# --- a whole set -------------------------------------------------------------

def read_ndjson(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_bytes().decode("utf-8").split("\n") if line]


def _tables(folder: Path, entries) -> dict[str, str]:
    out = {}
    for entry in entries:
        data = (folder / entry["path"]).read_bytes()
        if hashlib.sha256(data).hexdigest() != entry["sha256"]:
            raise MutantError(f"{entry['path']} does not match its hash")
        out[entry["name"]] = data.decode("ascii")
    return out


def jobs_of(set_folder: Path, fresh_folder: Path | None = None) -> list[dict]:
    manifest = _json(set_folder / "manifest.json")
    tasks = sorted(read_ndjson(set_folder / "tasks.ndjson"), key=lambda r: r["task_id"])
    labels = {r["task_id"]: r for r in read_ndjson(set_folder / "labels.ndjson")}
    variants = {r["task_id"]: r["params"].get("variant") for r in _json(set_folder / "dgp.yaml")["tasks"]}
    fresh = read_ndjson(fresh_folder / "labels.ndjson") if fresh_folder else []
    edits_sha = hashlib.sha256(EDITS.read_bytes()).hexdigest()
    position, jobs = Counter(), []
    for task in tasks:
        label = labels[task["task_id"]]
        jobs.append({
            "task": task, "label": label, "variant": variants.get(task["task_id"]),
            "family_index": position[label["family"]], "tables": _tables(set_folder, task["tables"]),
            "taskset_sha256": manifest["taskset_sha256"], "edits_sha256": edits_sha,
            "dev": manifest["taskset_id"] == DEV_TASKSET,
            "fresh_labels": [r for r in fresh if r["question_id"] == task["task_id"]],
            "fresh_folder": str(fresh_folder) if fresh_folder else None})
        position[label["family"]] += 1
    return jobs


def _fresh_runner(job: dict, runner):
    if not job.get("fresh_folder"):
        return None
    folder = Path(job["fresh_folder"])
    sets = {r["table_set_id"]: r["tables"] for r in read_ndjson(folder / "sets.ndjson")}
    family = job["label"]["family"]

    def run_fresh(code, question_id, table_set_id):
        # Only the programs of this question ask; the contract follows the program.
        named = code == (TRAPS / family / "naive.py").read_bytes().decode("utf-8")
        contract = contract_of(family, job.get("variant"), named)
        return runner(code, _tables(folder, sets[table_set_id]), contract, question_id, table_set_id)

    run_fresh.backend = runner.backend
    return run_fresh


def _work(job: dict) -> list[dict]:
    from b20_grade.backend import LocalRunner

    runner = LocalRunner(run_id=job.get("run_id"))
    return run_question(job, runner, _fresh_runner(job, runner))


def _write(path: Path, rows) -> None:
    from .csvout import ndjson_bytes

    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(ndjson_bytes(sorted(rows, key=lambda r: (r["task_id"], r["slot"], r["attempt_no"]))))


def run_set(set_folder: Path, fresh_folder: Path | None, out: Path, jobs: int = 1) -> list[dict]:
    """Run the mutants of a set. A question is written when all its attempts are done, so a
    stopped run continues with the questions that have no row yet."""
    from b20_grade.backend import new_run_id

    todo = jobs_of(set_folder, fresh_folder)
    rows = read_ndjson(out) if out.is_file() else []
    for row in rows:
        if (row["taskset_sha256"], row["edits_sha256"]) != (todo[0]["taskset_sha256"],
                                                          todo[0]["edits_sha256"]):
            raise MutantError(f"{out} holds rows of another set or another edit list")
    done = {r["task_id"] for r in rows}
    run_id = new_run_id()
    todo = [dict(j, run_id=run_id) for j in todo if j["task"]["task_id"] not in done]
    if jobs > 1:  # processes, not threads: the runner kills every child it finds
        with ProcessPoolExecutor(jobs) as pool:
            for future in as_completed([pool.submit(_work, j) for j in todo]):
                rows += future.result()
                _write(out, rows)
    else:
        for job in todo:
            rows += _work(job)
            _write(out, rows)
    return rows


# --- summary -----------------------------------------------------------------

def summary(rows: list[dict], labels: list[dict]) -> dict:
    """Counts of the evidence: counted, discarded by reason, empty slots, by family and type."""
    family = {r["task_id"]: r["family"] for r in labels}
    pairs = [(r["task_id"], r["type"]) for r in rows]
    if len(pairs) != len(set(pairs)):
        raise MutantError("a question has two rows of one type")
    counted = [r for r in rows if r["status"] == "counted"]
    per_task = Counter(r["task_id"] for r in counted)
    missing = Counter()
    for task_id, name in family.items():
        missing[name] += SLOTS - per_task[task_id]
    return {
        "questions": len(family),
        "attempts": len(rows),
        "counted": len(counted),
        "counted_judgement": sum(r["type"] == NAMED for r in counted),
        "counted_execution": sum(r["type"] != NAMED for r in counted),
        "discarded": dict(sorted(Counter(r["discard_reason"] for r in rows
                                         if r["status"] == "discarded").items())),
        "empty_slots": {k: v for k, v in sorted(missing.items()) if v},
        "questions_without_mutant": sorted(t for t in family if not per_task[t]),
        "same_result": sum(r["same_result_as"] is not None for r in counted),
        "by_family_and_type": dict(sorted(Counter(
            f"{family[r['task_id']]} {r['type']} {r['status']}" for r in rows).items())),
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="b20_traps.mutate", description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("build").add_argument("--check", action="store_true")
    run = commands.add_parser("run")
    run.add_argument("--set", type=Path, required=True, dest="folder")
    run.add_argument("--fresh", type=Path)
    run.add_argument("--out", type=Path)
    run.add_argument("--jobs", type=int, default=1)
    report = commands.add_parser("summary")
    report.add_argument("--set", type=Path, required=True, dest="folder")
    report.add_argument("--results", type=Path, required=True)
    args = parser.parse_args(argv)

    if args.command == "build":
        differ = build(check=args.check)
        if args.check:
            print("\n".join(differ) or "mutants match the families")
            return 1 if differ else 0
        print(f"{len(list(MUTANTS.glob('*/*.py')))} programs, {len(differ)} changed")
        return 0
    if args.command == "run":
        dev = _json(args.folder / "manifest.json")["taskset_id"] == DEV_TASKSET
        out = args.out or RESULTS / ("mutants-dev.ndjson" if dev else "mutants-analysis-v1.ndjson")
        rows = run_set(args.folder, args.fresh, out, args.jobs)
        labels = read_ndjson(args.folder / "labels.ndjson")
    else:
        rows, labels = read_ndjson(args.results), read_ndjson(args.folder / "labels.ndjson")
    print(json.dumps(summary(rows, labels), indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
