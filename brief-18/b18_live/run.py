"""The live suites of Brief 18: `llm-samples` and `smoke`. evals/run_live.sh starts this module.

It refuses to start, before any call, while a value waits for the owner or the plan does not carry the
hashes of the prompt, the configuration and the task set.
"""

import argparse
import hashlib
import sys
from pathlib import Path

from b18_live import request
from b18_live.grading import Grader, load_tasks
from plan.planfile import load_plan, plan_sha256, unfilled

ROOT = request.ROOT
PLAN_PATH = ROOT / "plan" / "analysis-plan-v1.yaml"
SUITES = ("llm-samples", "smoke")


def taskset_sha256(folder) -> str:
    return hashlib.sha256((Path(folder) / "SHA256SUMS").read_bytes()).hexdigest()


def _at(plan, path: str):
    for name in path.split("."):
        plan = plan.get(name) if isinstance(plan, dict) else None
    return plan


def problems(plan: dict, config: dict, folder) -> list[str]:
    """Why no live call may start yet. Empty means it may."""
    found = [f"waits for the owner: {name}" for name in config["awaiting_owner"]]
    inference = config["request"]["inference"]
    expected = {
        "llm.model_id": config["request"]["model_id"],
        "llm.temperature": inference["temperature"],
        "llm.max_tokens": inference["maxTokens"],
        "llm.prompt_sha256": request.prompt_sha256(),
        "llm.config_hash": request.config_hash(config),
        "llm.samples_per_task": config["samples_per_task"],
        "llm.splits": config["suites"]["llm-samples"]["splits"],
        "tasksets.llm.taskset_sha256": taskset_sha256(folder),
    }
    found += [f"unfilled in the plan: {path}" for path in unfilled(plan)]
    return found + [f"the plan differs in {path}" for path, value in expected.items() if _at(plan, path) != value]


def planned_tasks(suite: str, config: dict, tasks: list[dict]) -> list[dict]:
    """`smoke`: the first tasks of its split by ID. `llm-samples`: whole splits, mixed by hash of the ID."""
    chosen = []
    for split, count in config["suites"][suite]["splits"].items():
        rows = sorted((t for t in tasks if t["split"] == split), key=lambda t: t["task_id"])
        if len(rows) < count or (suite != "smoke" and len(rows) != count):
            raise ValueError(f"split {split} does not have the planned number of tasks")
        chosen += rows[:count]
    return sorted(chosen, key=lambda t: hashlib.sha256(t["task_id"].encode()).hexdigest())


def make_handler(grader: Grader, config: dict):
    from evalqueue import ModelCallError, nova_lite_cost

    def handle(attempt, call):
        task = attempt.payload["task"]
        arguments = request.build(task, config)
        for left in reversed(range(config["max_calls_per_attempt"])):
            try:
                response = call(**arguments)
                break
            except ModelCallError as error:
                # Bedrock could not read the tool call that the model wrote. That is an unreadable answer:
                # asking again would replace a bad sample by a better one.
                if "ModelErrorException" in str(error):
                    response = None
                    break
                if not left:
                    raise  # ends the run with code 1; a resume repeats this attempt
        return grader.rows(task, response, nova_lite_cost)

    return handle


def run_suite(suite: str, plan: dict, config: dict, folder, open_queue) -> int:
    """`open_queue(suite, plan_sha256, config_hash, max_calls)` returns the Queue; nothing is called before."""
    from evalqueue import EXIT_REFUSED, Attempt

    found = problems(plan, config, folder)
    if found:
        print("refused, no call was made:\n" + "\n".join(found), file=sys.stderr)
        return EXIT_REFUSED
    tasks = planned_tasks(suite, config, load_tasks(folder))
    digest = taskset_sha256(folder)
    attempts = [
        Attempt(task["task_id"], number, ("llm",), {"task": task, "taskset_sha256": digest})
        for task in tasks
        for number in range(1, config["samples_per_task"] + 1)
    ]
    grader = Grader(folder, [task["task_id"] for task in tasks])
    limit = config["max_calls_per_attempt"]
    queue = open_queue(suite, plan_sha256(plan), request.config_hash(config), limit)
    return queue.run(attempts, make_handler(grader, config))


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="run_live.sh", description=__doc__)
    parser.add_argument("suite", choices=SUITES)
    parser.add_argument("--resume", metavar="RUN_ID")
    args = parser.parse_args(argv)

    from evalqueue import EXIT_REFUSED, Queue, QueueError

    if not PLAN_PATH.is_file():
        print("refused, no call was made: plan/analysis-plan-v1.yaml is missing", file=sys.stderr)
        return EXIT_REFUSED

    def open_queue(suite, plan_hash, conf_hash, max_calls):
        return Queue.from_env(suite, args.resume, plan_hash, conf_hash, max_calls_per_attempt=max_calls)

    config = request.load_config()
    try:
        return run_suite(args.suite, load_plan(PLAN_PATH), config, ROOT / config["taskset"]["path"], open_queue)
    except QueueError as error:
        print(f"{type(error).__name__}: {error}", file=sys.stderr)
        return error.exit_code


if __name__ == "__main__":
    sys.exit(main())
