"""The live suites of Brief 20: agent-smoke and agent-contrast. Every model call goes through evalqueue.

Before the first call the hashes of the prompt and of the configuration are compared with
`agent-freeze-v1.json`, the task set with its SHA256SUMS. A live suite needs a filled plan that equals the one at its tag
(`plan-b20-v1`), so the checkout needs tags and history; `agent-contrast` also needs every input of the plan
to equal the files. `agent-smoke` runs on development questions, which the inputs of the plan do not name.
Nothing of a question, an answer or a score is
printed: the log of the job is public.

`--dry-run` does every check that needs no AWS and calls nothing.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import subprocess
import sys
from collections import Counter
from pathlib import Path

import evalqueue
from evalqueue import EXIT_CAP, EXIT_DONE, EXIT_REFUSED, Attempt, ModelCallError, Queue, QueueError

from b20_agent import loop, rows, tools, view
from b20_agent.analyst import Analyst, AnalystRefused, LambdaTransport
from evals import agent_wiring

BRIEF = Path(__file__).resolve().parents[1]
CONFIG_PATH = BRIEF / "b20_agent" / "config-v1.json"
FREEZE_PATH = BRIEF / "evals" / "agent-freeze-v1.json"
PLAN_PATH = BRIEF / "plan" / "analysis-plan-v1.yaml"
EXECUTOR_CONTRACT = BRIEF / "sandbox" / "executor-contract-v1.md"
DETAIL_FILES = {"agent-contrast": "b20-agent-detail.ndjson", "agent-smoke": "b20-agent-smoke-detail.ndjson"}
SOURCE_DIRS = ("b20_agent", "b20_verify", "b20_grade")
SOURCE_FILES = ("b20_exec/canon.py", "b20_exec/contract.py", "b20_exec/relations.py",
                "contracts/analysis-contract-v1.schema.json", "evals/agent_wiring.py", "evals/run_suite.py")


class NotReady(Exception):
    """An input of the run is missing or differs; nothing has been called."""


class _OutOfTime(Exception):
    pass


class _OverSuiteCap(Exception):
    pass


def load_config() -> dict:
    return json.loads(CONFIG_PATH.read_text(encoding="utf-8"))


def file_sha256(path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def source_sha256(root: Path, folders=(), files=()) -> str:
    """Hash of the sorted list of paths and hashes of the sources."""
    paths = [root / name for name in files]
    for folder in folders:
        paths += [p for p in (root / folder).rglob("*") if p.is_file() and p.suffix in (".py", ".json", ".txt")]
    lines = "".join(f"{file_sha256(p)}  {p.relative_to(root).as_posix()}\n" for p in sorted(set(paths), key=lambda p: p.relative_to(root).as_posix()))
    return hashlib.sha256(lines.encode()).hexdigest()


def read_ndjson(path: Path) -> list[dict]:
    return [json.loads(line) for line in Path(path).read_bytes().decode("utf-8").split("\n") if line]


def checked_files(folder: Path, names) -> str:
    """Compare the named files with SHA256SUMS; returns the hash of the set."""
    sums = folder / "SHA256SUMS"
    if not sums.is_file():
        raise NotReady(f"no SHA256SUMS in {folder.name}")
    listed = {}
    for line in sums.read_text(encoding="utf-8").splitlines():
        digest, name = line.split(maxsplit=1)
        listed[name.lstrip("*")] = digest
    for name in names:
        if not (folder / name).is_file() or listed.get(name) != file_sha256(folder / name):
            raise NotReady(f"{folder.name}/{name} is missing or does not match SHA256SUMS")
    return file_sha256(sums)


def load_taskset(folder: Path, fresh: Path | None) -> dict:
    digest = checked_files(folder, ["tasks.ndjson", "labels.ndjson"])
    tasks = sorted(read_ndjson(folder / "tasks.ndjson"), key=lambda t: t["task_id"])
    labels = {row["task_id"]: row for row in read_ndjson(folder / "labels.ndjson")}
    if set(labels) != {t["task_id"] for t in tasks}:
        raise NotReady("tasks and labels name different questions")
    checked_files(folder, [t["path"] for task in tasks for t in task["tables"]])
    fresh_labels = None
    if fresh is not None:
        checked_files(fresh, ["sets.ndjson", "labels.ndjson"])
        fresh_labels = read_ndjson(fresh / "labels.ndjson")
    return {"folder": folder, "tasks": tasks, "labels": labels, "fresh_labels": fresh_labels, "sha256": digest}


def plan_sha256(path: Path) -> str:
    """As brief-16/plan/planfile.py: the parsed plan written again with sorted keys."""
    if not path.is_file():
        raise NotReady("the analysis plan is missing")
    import yaml

    plan = yaml.safe_load(path.read_text(encoding="utf-8"))
    text = yaml.safe_dump(plan, sort_keys=True, allow_unicode=True, default_flow_style=False, width=float("inf"))
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _plan_tool():
    """tools/plan_hash.py, loaded by path: the job of evals-live.yml has no tools/ of this brief on its path."""
    spec = importlib.util.spec_from_file_location("b20_plan_hash", BRIEF / "tools" / "plan_hash.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def git_output(*args) -> str:
    return subprocess.run(["git", *args], cwd=BRIEF, capture_output=True, check=True,
                          timeout=120).stdout.decode("utf-8")


def check_tag(path: Path, git=git_output) -> dict:
    """The plan is filled and is the one at its tag, which the checked out commit contains."""
    if not path.is_file():
        raise NotReady("the analysis plan is missing")
    tool = _plan_tool()
    try:
        plan = tool.load_plan(path)
    except tool.PlanError as error:
        raise NotReady(f"the analysis plan cannot be read: {error}") from None
    missing = tool.unfilled(plan)
    if missing:
        raise NotReady("the plan is not filled: " + ", ".join(missing))
    tag = f"plan-b20-v{plan.get('version')}"
    if plan.get("tag") != tag:
        raise NotReady(f"the plan does not name the tag {tag}")
    try:
        tagged = git("show", f"refs/tags/{tag}:./plan/{path.name}")
        git("merge-base", "--is-ancestor", f"refs/tags/{tag}^{{commit}}", "HEAD")
    except (OSError, subprocess.SubprocessError):
        raise NotReady(f"the tag {tag} is missing, or is not in the history of this checkout "
                       "(it must be fetched with tags and full history)") from None
    if tool.canonical(tool.parse_plan(tagged)) != tool.canonical(plan):
        raise NotReady(f"the plan differs from the one tagged {tag}")
    return plan


def check_plan_inputs(plan: dict, config: dict, suite: str, taskset_sha256: str, root: Path = BRIEF) -> None:
    """Every hash and setting that the plan names for the contrast, against the files of this checkout."""
    def digest(*parts) -> str | None:
        path = root.joinpath(*parts)
        return file_sha256(path) if path.is_file() else None

    spec = config["suites"][suite]
    contrast = plan["analyses"]["contrast"]
    agent = plan["agent"]
    described = {"tools": tools.schemas(), "descriptions": tools.DESCRIPTIONS}
    actual = {
        "inputs.taskset_sha256": (plan["inputs"]["taskset_sha256"], taskset_sha256),
        "inputs.fresh_tables_sha256": (plan["inputs"]["fresh_tables_sha256"], digest(spec["fresh"], "SHA256SUMS")),
        "inputs.mutants_sha256": (plan["inputs"]["mutants_sha256"],
                                  digest("results", "detail", "mutants-analysis-v1.ndjson")),
        "inputs.lock_sha256": (plan["inputs"]["lock_sha256"], digest("requirements.txt")),
        "agent.model_id": (agent["model_id"], config["model_id"]),
        "agent.prompt_sha256": (agent["prompt_sha256"], view.prompt_sha256()),
        "agent.tools_sha256": (agent["tools_sha256"],
                               hashlib.sha256(view.canonical_json(described)).hexdigest()),
        "agent.inference": (agent["inference"], {
            "temperature": str(config["temperature"]), "top_p": str(config["top_p"]),
            "max_tokens": config["max_tokens"], "tool_choice": config["tool_choice"]}),
        "agent.max_calls_per_trial": (agent["max_calls_per_trial"], config["max_calls"]),
        "analyses.contrast.trials": (contrast["trials"], spec["trials"]),
        "analyses.contrast.call_cap.run": (contrast["call_cap"]["run"], spec["call_cap"]),
    }
    differ = [name for name, (planned, found) in actual.items() if planned != found]
    try:
        code = _plan_tool().code_hashes(root)
    except (OSError, ValueError) as error:
        raise NotReady(f"a file of the plan cannot be hashed: {type(error).__name__}") from None
    differ += [f"code.{name}" for name, value in code.items() if plan["code"].get(name) != value]
    if differ:
        raise NotReady("the files differ from the plan: " + ", ".join(sorted(differ)))


def config_hash(config: dict, suite: str, taskset_sha256: str, packages: dict) -> str:
    """Hash of everything that decides an answer or its grade."""
    value = {
        **{name: config[name] for name in ("model_id", "region", "temperature", "top_p", "max_tokens",
                                           "tool_choice", "max_calls", "seeds", "limits", "chars",
                                           "price_version")},
        "prompt_sha256": view.prompt_sha256(),
        "suite": config["suites"][suite],
        "sources_sha256": source_sha256(BRIEF, SOURCE_DIRS, SOURCE_FILES),
        "evalqueue_sha256": source_sha256(Path(evalqueue.__file__).resolve().parent, ["."]),
        "executor_contract_sha256": file_sha256(EXECUTOR_CONTRACT),
        "package_sha256": {name: packages[name] for name in ("sandbox", "analyst")},
        "taskset_sha256": taskset_sha256,
    }
    return hashlib.sha256(view.canonical_json(value)).hexdigest()


def check_freeze(path: Path, config: dict, suite: str, taskset_sha256: str) -> tuple[str, dict]:
    if not path.is_file():
        raise NotReady("the agent is not frozen: agent-freeze-v1.json is missing")
    freeze = json.loads(path.read_text(encoding="utf-8"))
    if freeze.get("prompt_sha256") != view.prompt_sha256():
        raise NotReady("the prompt is not the frozen one")
    computed = config_hash(config, suite, taskset_sha256, freeze["package_sha256"])
    if freeze["config_hash"].get(suite) != computed:
        raise NotReady("the configuration is not the frozen one")
    return computed, freeze["package_sha256"]


def attempts_for(taskset: dict, trials: int, only=None) -> list[Attempt]:
    """By trial, inside it by task_id (a hash, so the order says nothing about the family).
    `only` is a list of [task_id, trial_no] for a repeat after a defect of the tool; both arms always.
    """
    wanted = None if only is None else {(task_id, trial_no) for task_id, trial_no in only}
    out = [Attempt(task["task_id"], trial, rows.ARMS, {"task": task, "taskset_sha256": taskset["sha256"]})
           for trial in range(1, trials + 1) for task in taskset["tasks"]
           if wanted is None or (task["task_id"], trial) in wanted]
    if wanted is not None and len(out) != len(wanted):
        raise NotReady("the list of repeated attempts names unknown attempts")
    return out


def calls_since_start(queue: Queue) -> int:
    """The first job of a run stores the counter of the brief; a resumed one counts from that value. Calls of
    another Brief 20 run between two jobs count too, which only makes the cap stricter."""
    backend, name = queue.backend, "suite-start.json"
    stored = backend.get(name)
    if stored is None:
        stored = json.dumps({"calls_used": backend.calls_used()}).encode() + b"\n"
        backend.put_once(name, stored)
    return backend.calls_used() - json.loads(stored)["calls_used"]


class Suite:
    """One run of the queue over the attempts, with the restarts of discarded attempts."""

    def __init__(self, queue: Queue, analyst: Analyst, taskset: dict, config: dict, call_cap: int,
                 detail_path: Path | None = None):
        self.queue, self.analyst, self.taskset, self.config = queue, analyst, taskset, config
        self.call_cap, self.detail_path = call_cap, detail_path
        # Calls of the suite over all jobs of this run, discarded attempts included.
        self.calls = calls_since_start(queue)
        self.details: list[dict] = []
        self.restarts: Counter = Counter()

    def note(self, detail: dict) -> None:
        detail = {"run_id": self.queue.settings.run_id, **detail}
        self.details.append(detail)
        # The disk of the job is gone when it ends, so each record also goes to the run folder of the bucket.
        # Not .ndjson and not detail/: pull_results.py reads those as result lines and probe fixtures.
        name = (f"side/{self.queue.suite_id}-{detail['trial_no']}-{detail['task_id']}-"
                f"{self.queue.settings.holder}-{len(self.details)}.json")
        self.queue.backend.put_once(name, (json.dumps(detail, sort_keys=True) + "\n").encode())
        if self.detail_path is not None:
            self.detail_path.parent.mkdir(parents=True, exist_ok=True)
            with self.detail_path.open("a", encoding="utf-8", newline="\n") as file:
                file.write(json.dumps(detail, sort_keys=True) + "\n")

    def handle(self, attempt, call):
        self.current = (attempt.task_id, attempt.trial_no)
        left = (self.queue.settings.deadline - self.queue.backend.clock.now()).total_seconds()
        if left < 60 * self.config["exec_seconds_estimate"] + 60:
            self.stop = "time"
            raise _OutOfTime()
        if self.calls + self.config["max_calls"] > self.call_cap:
            self.stop = "cap"
            raise _OverSuiteCap()
        made = 0
        tokens = {"input_tokens": 0, "output_tokens": 0}  # a discarded attempt still paid them

        def counted(**request):
            nonlocal made
            made += 1
            self.calls += 1
            response = call(**request)
            usage = response.get("usage") or {}
            tokens["input_tokens"] += int(usage.get("inputTokens", 0))
            tokens["output_tokens"] += int(usage.get("outputTokens", 0))
            return response

        task = attempt.payload["task"]
        base = {"task_id": attempt.task_id, "trial_no": attempt.trial_no}
        try:
            env = agent_wiring.environment(call=counted, analyst=self.analyst, config=self.config,
                                           taskset=self.taskset["folder"])
            record = loop.run_attempt(task, env)
            built, detail = agent_wiring.result_rows(
                task, self.taskset["labels"][attempt.task_id], record, self.analyst,
                self.taskset["fresh_labels"], self.config["model_id"])
        except (ModelCallError, *agent_wiring.TOOL_FAILURES) as error:
            self.stop = "discard"
            self.note({**base, "discarded": type(error).__name__, "n_calls": made, **tokens})
            raise
        except AnalystRefused as error:
            print(f"the analyst refused: {error}; the run stops", file=sys.stderr)
            self.note({**base, "discarded": "refused", "n_calls": made, **tokens})
            raise
        self.note({**base, **detail})
        print(f"attempt trial {attempt.trial_no}, suite calls {self.calls}: calls {made}, "
              f"declared {detail['declared']}, ok runs {detail['ok_runs']}, "
              f"submissions {detail['accepted_submissions']}, "
              f"budget used {self.queue.backend.calls_used()} of {self.queue.settings.call_cap}")
        return built

    def run(self, attempts) -> int:
        while True:
            self.stop, self.current = None, None
            code = self.queue.run(attempts, self.handle)
            if self.stop == "time":
                return evalqueue.EXIT_AGAIN
            if self.stop == "cap":
                print("the call cap of the suite is used up", file=sys.stderr)
                return EXIT_CAP
            if self.stop == "discard" and self.restarts[self.current] < self.config["max_restarts"]:
                self.restarts[self.current] += 1
                print(f"attempt discarded, start {self.restarts[self.current] + 1}", file=sys.stderr)
                continue
            return code


def stored_first_rows(queue: Queue, attempts) -> list[dict]:
    """The `agent_first` rows of those of the given attempts that the run already holds."""
    held = set(queue.backend.list_names("attempts/"))
    names = [attempt.object_name(queue.suite_id) for attempt in attempts]
    return [row for name in names if name in held
            for row in map(json.loads, queue.backend.get(name).decode("utf-8").splitlines())
            if row.get("arm") == rows.ARMS[0]]


def smoke_gate(details: list[dict], planned: int, code: int, earlier: list[dict] = ()) -> dict:
    """What the smoke run says about going on. Decision 26 of the owner: a weak model does not stop the
    main run; only a smoke run without a single accepted submission does. The budget, the estimate of time
    and cost and the leak check of the stored records are checked by hand.

    `earlier` are the `agent_first` rows of attempts that an earlier job of a resumed run finished. A row does
    not say whether a submission was accepted, only an outcome other than `no_answer` shows it, so their count
    is a lower bound. Declarations, ok runs and discarded attempts are those of this job only.
    """
    done = [d for d in details if "discarded" not in d]
    found = {
        "complete": code == EXIT_DONE and len(done) + len(earlier) == planned,
        "within_six_calls": all(d["n_calls"] <= 6 for d in done),
        "accepted_submissions": (sum(d["accepted_submissions"] > 0 for d in done)
                                 + sum(row["outcome"] != "no_answer" for row in earlier)),
        "declarations": sum(d["declared"] for d in done),
        "ok_runs": sum(d["ok_runs"] > 0 for d in done),
        "discarded": len(details) - len(done),
        "from_an_earlier_job": len(earlier),
    }
    found["go"] = found["complete"] and found["within_six_calls"] and found["accepted_submissions"] > 0
    return found


def arguments(argv):
    config = load_config()
    parser = argparse.ArgumentParser(prog="run_live.sh", description=__doc__)
    parser.add_argument("suite", choices=sorted(config["suites"]))
    parser.add_argument("--resume", metavar="RUN_ID")
    parser.add_argument("--dry-run", action="store_true", help="every check without AWS, no call")
    parser.add_argument("--attempts", type=Path, help="repeat only these [task_id, trial_no] pairs")
    parser.add_argument("--detail-dir", type=Path, default=BRIEF / "results" / "detail")
    return parser.parse_args(argv), config


def prepare(args, config) -> dict:
    """Everything that can be checked before a call."""
    suite = config["suites"][args.suite]
    fresh = None if suite["fresh"] is None else BRIEF / suite["fresh"]
    taskset = load_taskset(BRIEF / suite["taskset"], fresh)
    if len(taskset["tasks"]) != suite["questions"]:
        raise NotReady(f"the task set has not {suite['questions']} questions")
    computed, packages = check_freeze(FREEZE_PATH, config, args.suite, taskset["sha256"])
    plan = check_tag(PLAN_PATH)
    if args.suite == "agent-contrast":
        check_plan_inputs(plan, config, args.suite, taskset["sha256"])
    only = None if args.attempts is None else json.loads(args.attempts.read_text(encoding="utf-8"))
    return {"taskset": taskset, "plan_sha256": plan_sha256(PLAN_PATH), "config_hash": computed,
            "packages": packages, "attempts": attempts_for(taskset, suite["trials"], only),
            "call_cap": suite["call_cap"]}


def main(argv=None) -> int:
    args, config = arguments(argv)
    try:
        ready = prepare(args, config)
        if args.dry_run:
            print(f"dry run of {args.suite}: {len(ready['attempts'])} attempts, at most "
                  f"{ready['call_cap']} calls, config_hash {ready['config_hash']}; nothing was called")
            return EXIT_DONE
        queue = Queue.from_env(args.suite, args.resume, ready["plan_sha256"], ready["config_hash"],
                               max_calls_per_attempt=config["max_calls"])
        analyst = Analyst(
            LambdaTransport(), run_id=queue.settings.run_id,
            executor_contract_sha256=file_sha256(EXECUTOR_CONTRACT), limits=config["limits"],
            seeds=config["seeds"], model_id=config["model_id"], prompt_sha256=view.prompt_sha256(),
            sandbox_package_sha256=ready["packages"]["sandbox"])
        suite = Suite(queue, analyst, ready["taskset"], config, ready["call_cap"],
                      args.detail_dir / DETAIL_FILES[args.suite])
        smoke = args.suite == "agent-smoke"
        earlier = stored_first_rows(queue, ready["attempts"]) if smoke else []
        code = suite.run(ready["attempts"])
    except NotReady as error:
        print(f"refused: {error}", file=sys.stderr)
        return EXIT_REFUSED
    except QueueError as error:
        print(f"{type(error).__name__}: {error}", file=sys.stderr)
        return error.exit_code
    if args.suite == "agent-smoke":
        print("smoke gate:", json.dumps(smoke_gate(suite.details, len(ready["attempts"]), code, earlier),
                                        sort_keys=True))
    return code


if __name__ == "__main__":
    sys.exit(main())
