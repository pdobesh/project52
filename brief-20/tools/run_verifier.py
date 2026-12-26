"""The main measurement (plan phase 10, design C): the layer over every mutant and every reference.

    python tools/run_verifier.py layer   --set DIR --fresh DIR --mutants FILE [--work DIR] [--out DIR]
    python tools/run_verifier.py scripts --set DIR --fresh DIR [--out DIR]

On the set ``analysis-v1`` it starts only when the plan is filled and equals the one tagged
``plan-b20-v1``, the code hashes equal those of the plan, the verifier matches its lock, ``brief-20``
is clean and no result exists. Nothing but the number of finished analyses is printed during the run.
A stopped run goes on from the work folder. The development set needs none of this, but ``--out``
must then point outside the repository. No model is called.
"""

from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tools")]

import plan_hash  # noqa: E402

TAG = "plan-b20-v1"
DEV_TASKSET = "analysis-dev-v1"
RESULTS = ROOT / "results"
ROW_KEYS = ("run_id", "suite_id", "task_id", "arm", "source", "taskset_sha256", "plan_sha256",
            "config_hash", "trial_no", "outcome", "is_correct", "violation", "synthetic",
            "input_tokens", "output_tokens", "cost_usd", "latency_ms", "occurred_at")


class Refused(Exception):
    """A safeguard does not hold; nothing was measured."""


def _git(root, *args) -> str:
    return subprocess.run(["git", *args], cwd=root, capture_output=True, check=True,
                          timeout=120).stdout.decode("utf-8", "replace")


def safeguards(set_folder: Path, targets, root=ROOT, git=_git, hashes=None, locked=None) -> str:
    """``plan_sha256`` when a measured run on a protected set may start, else ``Refused``."""
    path = Path(root) / "plan" / "analysis-plan-v1.yaml"
    plan = plan_hash.load_plan(path)
    missing = plan_hash.unfilled(plan)
    if missing:
        raise Refused("the plan is not filled: " + ", ".join(missing))
    try:
        tagged = git(root, "show", f"{TAG}:./plan/analysis-plan-v1.yaml")
    except (OSError, subprocess.SubprocessError):
        raise Refused(f"the tag {TAG} is missing") from None
    if plan_hash.canonical(plan_hash.parse_plan(tagged)) != plan_hash.canonical(plan):
        raise Refused(f"the plan differs from the one tagged {TAG}")
    sums = hashlib.sha256((Path(set_folder) / "SHA256SUMS").read_bytes()).hexdigest()
    if plan["inputs"]["taskset_sha256"] != sums:
        raise Refused("the task set is not the one of the plan")
    actual = (hashes or plan_hash.code_hashes)(root)
    differ = sorted(k for k, v in actual.items() if plan["code"].get(k) != v)
    if differ:
        raise Refused("code differs from the plan: " + ", ".join(differ))
    if locked is None:
        from b20_verify.lock import require_locked as locked
    locked()
    if git(root, "status", "--porcelain", "--", ".").strip():
        raise Refused("brief-20 has uncommitted changes")
    for target in targets:
        if Path(target).exists():
            raise Refused(f"a result exists already: {Path(target).name}")
    return plan_hash.plan_sha256(plan)


def guarded(set_folder: Path, out: Path, names, work=None) -> tuple[str | None, str]:
    """(plan hash or null, taskset id). The development set writes only outside the repository."""
    manifest = json.loads((Path(set_folder) / "manifest.json").read_text(encoding="utf-8"))
    # The manifest is in no hash: the set of the plan stays protected whatever it calls itself.
    if manifest["taskset_id"] == DEV_TASKSET and not _is_planned_set(set_folder):
        if out is None or ROOT.parent in Path(out).resolve().parents:
            raise Refused("the development set writes only with --out outside the repository")
        return None, manifest["taskset_id"]
    base = Path(out or RESULTS)
    if base.resolve() != RESULTS.resolve():
        raise Refused("a measured run writes only to results/: one pass, one place")
    targets = [base / name for name in names]
    return safeguards(set_folder, targets), manifest["taskset_id"]


def _is_planned_set(set_folder: Path) -> bool:
    sums = Path(set_folder) / "SHA256SUMS"
    if not sums.is_file():
        return False
    planned = plan_hash.load_plan()["inputs"]["taskset_sha256"]
    return hashlib.sha256(sums.read_bytes()).hexdigest() == planned


def require_planned_mutants(path: Path, plan_path=None) -> None:
    plan = plan_hash.load_plan(plan_path) if plan_path else plan_hash.load_plan()
    if hashlib.sha256(Path(path).read_bytes()).hexdigest() != plan["inputs"]["mutants_sha256"]:
        raise Refused("the mutant evidence is not the one of the plan")


def now() -> str:
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def row(*, run_id, suite_id, task_id, arm, taskset_sha256, plan_sha256, config_hash, trial_no,
        outcome, latency_ms) -> dict:
    values = (run_id, suite_id, task_id, arm, "measured", taskset_sha256, plan_sha256, config_hash,
              trial_no, outcome, outcome == "correct", outcome in ("wrong", "trap"), True, 0, 0, "0",
              latency_ms, now())
    return dict(zip(ROW_KEYS, values))


# --- analyses -----------------------------------------------------------------

def analyses_of(jobs: list[dict], evidence: list[dict]) -> list[dict]:
    """One analysis per counted mutant and per reference, ordered by task_id and mutant order."""
    from b20_exec.contract import contract_sha256
    from b20_traps import mutate

    by_task: dict[str, list] = {}
    for item in evidence:
        if item["status"] == "counted":
            by_task.setdefault(item["task_id"], []).append(item)
    out = []
    for job in sorted(jobs, key=lambda j: j["task"]["task_id"]):
        family, task_id = job["label"]["family"], job["task"]["task_id"]
        chosen = [(m["type"], m["trial_no"], m["outcome"], m)
                  for m in sorted(by_task.get(task_id, []), key=lambda m: m["trial_no"])]
        chosen.append(("reference", 1, "correct", None))
        for arm, trial_no, outcome, mutant in chosen:
            named = arm == mutate.NAMED
            if arm == "reference":
                path = mutate.TRAPS / family / "reference.py"
            else:
                path = (mutate.TRAPS / family / "naive.py") if named \
                    else mutate.MUTANTS / family / f"{arm}.py"
            code = path.read_bytes().decode("utf-8")
            if mutant and mutant["code_sha256"] != hashlib.sha256(path.read_bytes()).hexdigest():
                raise Refused(f"a mutant of task {task_id} has no grade for its current bytes")
            contract = mutate.contract_of(family, job.get("variant"), named)
            if mutant and mutant.get("contract_sha256") not in (None, contract_sha256(contract)):
                raise Refused(f"a mutant of task {task_id} was graded with another contract")
            out.append({"task": job["task"], "tables": job["tables"], "arm": arm,
                        "trial_no": trial_no, "graded": outcome, "code": code, "contract": contract})
    return out


class LocalLauncher:
    """What the layer calls to run the same program again, on changed tables."""

    backend = "local"

    def __init__(self, item, run_id, run_local=None):
        if run_local is None:
            from b20_exec.local import run_local
        self.run_local, self.item, self.run_id = run_local, item, run_id
        self.table_set_id = Path(item["task"]["tables"][0]["path"]).parent.name

    def execute(self, relation="none", relation_index=0) -> dict:
        item = self.item
        return self.run_local(
            code=item["code"], tables=item["tables"], contract=item["contract"], seeds=[20270101],
            question_id=item["task"]["task_id"], table_set_id=self.table_set_id, relation=relation,
            relation_index=relation_index, run_id=self.run_id, dictionary=item["task"]["dictionary"])

    def run(self, relation, relation_index) -> dict:
        info = None
        if relation not in ("none", "replay"):
            from b20_exec import relations

            info = relations.apply_relation(
                relation, tables=self.item["tables"], contract=self.item["contract"],
                dictionary=self.item["task"]["dictionary"], table_set_id=self.table_set_id,
                relation_index=relation_index, code=self.item["code"])["info"]
            if not info.get("applicable", True):
                return {"exit_status": "ok", "result_vars": {}, "run_log": {}, "relation_info": info}
        return {**self.execute(relation, relation_index), "relation_info": info}


def analyse(item: dict, run_id: str, launcher_of=LocalLauncher, verify=None, profile=None) -> dict:
    """The verdict of the layer on one analysis. A crash of the layer counts against the layer."""
    from b20_exec.contract import contract_sha256
    from b20_verify import InfraError

    if verify is None:
        from b20_verify import verify
    if profile is None:
        from b20_verify.profile import data_profile as profile
    launcher = launcher_of(item, run_id)
    execution = launcher.execute()
    # Every mutant and reference ran "ok" when it was graded. Anything else here is the machine (a timeout
    # under load), and must not count as a block of the layer.
    if execution.get("infra_error") or execution["exit_status"] != "ok":
        raise InfraError(f"the program did not run: {execution['exit_status']}")
    task = item["task"]
    started = time.monotonic()
    layer_error, found = None, None
    try:
        found = verify({
            "code": item["code"], "contract": item["contract"], "dictionary": task["dictionary"],
            "answer_spec": task["answer_spec"], "result_vars": execution["result_vars"],
            "run_log": execution["run_log"], "exit_status": execution["exit_status"],
            "code_sha256": hashlib.sha256(item["code"].encode("utf-8")).hexdigest(),
            "contract_sha256": contract_sha256(item["contract"]),
            "data_profile": profile(item["tables"], task["dictionary"]),
        }, launcher, "full")
    except InfraError:
        raise
    except Exception as error:  # noqa: BLE001 - reported as layer_error, never as a pass of a reference
        layer_error = type(error).__name__
    if found is None:
        verdict = generic = "block" if item["arm"] == "reference" else "pass"
    else:
        verdict, generic = found.verdict, found.generic_verdict
    return {
        "task_id": task["task_id"], "arm": item["arm"], "trial_no": item["trial_no"],
        "graded_outcome": item["graded"], "verdict": verdict, "generic_verdict": generic,
        "findings": sorted(f["code"] for f in found.findings) if found else [],
        "generic_findings": sorted(f["code"] for f in found.generic_findings) if found else [],
        "n_runs": found.n_runs if found else None, "replay_ok": found.replay_ok if found else None,
        "layer_error": layer_error,
        "code_sha256": hashlib.sha256(item["code"].encode("utf-8")).hexdigest(),
        "latency_ms": round((time.monotonic() - started) * 1000, 1),
    }


def rows_of(detail: dict, meta: dict) -> list[dict]:
    """The row of the arm and, when the generic checks ran, that of ``<arm>_generic``."""
    out = []
    for arm, verdict in ((detail["arm"], detail["verdict"]),
                         (f"{detail['arm']}_generic", detail["generic_verdict"])):
        if verdict is None:
            continue
        outcome = "escalated" if verdict == "block" else detail["graded_outcome"]
        out.append(row(task_id=detail["task_id"], arm=arm, trial_no=detail["trial_no"],
                       outcome=outcome, latency_ms=detail["latency_ms"], **meta))
    return out


def check_rows(rows: list[dict]) -> None:
    keys = [(r["suite_id"], r["task_id"], r["arm"], r["trial_no"]) for r in rows]
    if len(keys) != len(set(keys)):
        raise ValueError("two rows have the same suite, task, arm and trial")
    for item in rows:
        if tuple(item) != ROW_KEYS and set(item) != set(ROW_KEYS):
            raise ValueError("a row does not have the fields of eval-result-v1")


def write_ndjson(path: Path, rows) -> None:
    """Written beside the target and moved, so a result is complete or absent."""
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_suffix(path.suffix + ".part")
    part.write_bytes("".join(json.dumps(r, sort_keys=True, separators=(",", ":")) + "\n"
                             for r in rows).encode("utf-8"))
    os.replace(part, path)


def _key(item: dict) -> str:
    return f"{item['task']['task_id']}-{item['arm']}-{item['trial_no']}"


def _work(job):
    item, run_id, work = job
    detail = analyse(item, run_id)
    write_ndjson(Path(work) / f"{_key(item)}.json", [detail])
    return detail


def run_layer(items, work: Path, meta: dict, out: Path, jobs=1, work_fn=_work, say=print) -> list[dict]:
    """Each finished analysis is one file of ``work``; finished ones are not repeated."""
    work.mkdir(parents=True, exist_ok=True)
    stamp = work / "run.json"
    identity = {k: meta[k] for k in ("taskset_sha256", "plan_sha256", "config_hash")}
    if stamp.is_file():
        saved = json.loads(stamp.read_text(encoding="utf-8"))
        if {k: saved[k] for k in identity} != identity:
            raise Refused("the work folder belongs to another set, plan or verifier")
        meta = {**meta, "run_id": saved["run_id"]}
    else:
        stamp.write_text(json.dumps({**identity, "run_id": meta["run_id"]}), encoding="utf-8")
    todo = [(item, meta["run_id"], str(work)) for item in items
            if not (work / f"{_key(item)}.json").is_file()]
    done = len(items) - len(todo)

    def step():
        nonlocal done
        done += 1
        say(f"analyses done: {done} of {len(items)}")

    if jobs > 1:  # processes, not threads: the runner kills every child it finds
        with ProcessPoolExecutor(jobs) as pool:
            for future in as_completed([pool.submit(work_fn, j) for j in todo]):
                future.result()
                step()
    else:
        for job in todo:
            work_fn(job)
            step()
    details = [json.loads((work / f"{_key(item)}.json").read_text(encoding="utf-8"))
               for item in items]
    rows = [r for d in details for r in rows_of(d, meta)]
    check_rows(rows)
    write_ndjson(out / "detail" / "b20-verifier-detail.ndjson", details)
    write_ndjson(out / "b20-verifier.ndjson", rows)
    shutil.rmtree(work)
    return rows


def script_rows(jobs: list[dict], meta: dict) -> list[dict]:
    """``reference_script`` and ``naive_script``: graded, without the layer."""
    from b20_grade.backend import LocalRunner
    from b20_grade.grade import grade
    from b20_traps import mutate

    runner, out = LocalRunner(run_id=meta["run_id"]), []
    for job in sorted(jobs, key=lambda j: j["task"]["task_id"]):
        task, label = job["task"], job["label"]
        fresh = mutate._fresh_runner(job, runner)
        for arm, which, named in (("reference_script", "reference", False),
                                  ("naive_script", "naive", label.get("mistake_name") is not None)):
            code = (mutate.TRAPS / label["family"] / f"{which}.py").read_bytes().decode("utf-8")
            contract = mutate.contract_of(label["family"], job.get("variant"), named)
            started = time.monotonic()
            execution = runner(code, job["tables"], contract, task["task_id"],
                               Path(task["tables"][0]["path"]).parent.name)
            graded = grade(task, label, {
                "question_id": task["task_id"], "code": code, "model_id": None,
                "code_sha256": hashlib.sha256(code.encode("utf-8")).hexdigest()}, execution,
                fresh_runner=fresh, fresh_labels=job.get("fresh_labels"))
            out.append(row(task_id=task["task_id"], arm=arm, trial_no=1, outcome=graded.outcome,
                           latency_ms=round((time.monotonic() - started) * 1000, 1), **meta))
    check_rows(out)
    return out


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("command", choices=("layer", "scripts"))
    parser.add_argument("--set", type=Path, required=True, dest="folder")
    parser.add_argument("--fresh", type=Path)
    parser.add_argument("--mutants", type=Path, help="evidence of the mutants of this set")
    parser.add_argument("--work", type=Path)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--jobs", type=int, default=1)
    args = parser.parse_args(argv)

    names = ("b20-verifier.ndjson", "detail/b20-verifier-detail.ndjson") \
        if args.command == "layer" else ("b20-scripts.ndjson",)
    try:
        plan_sha256, taskset_id = guarded(args.folder, args.out, names)
        from b20_grade.backend import new_run_id
        from b20_traps import mutate
        from b20_verify.lock import verifier_sha256

        out = args.out or RESULTS
        jobs = mutate.jobs_of(args.folder, args.fresh)
        meta = {"run_id": new_run_id(), "plan_sha256": plan_sha256,
                "taskset_sha256": jobs[0]["taskset_sha256"]}
        if args.command == "scripts":
            meta.update(suite_id="b20-scripts", config_hash=None)
            write_ndjson(out / "b20-scripts.ndjson", script_rows(jobs, meta))
        else:
            if args.mutants is None:
                raise Refused("layer needs --mutants")
            meta.update(suite_id="b20-verifier", config_hash=verifier_sha256()[:16])
            if plan_sha256 is not None:
                require_planned_mutants(args.mutants)
            items = analyses_of(jobs, mutate.read_ndjson(args.mutants))
            work = args.work or ROOT / ".scratch" / f"verifier-{taskset_id}"
            run_layer(items, work, meta, out, args.jobs)
    except Refused as refused:
        print(f"refused: {refused}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
