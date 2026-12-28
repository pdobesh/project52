"""The live suites of Brief 16: pilot, ab, aa and probe. Every model call goes through evalqueue."""
import argparse
import hashlib
import json
import sys
from pathlib import Path

from evalqueue import EXIT_REFUSED, Attempt, ModelCallError, Queue, QueueError
from evals import prompting
from evals.baseline import RULES_FILE
from evals.grading import Grader, grade_response, load_tasks
from evals.sequential import replay
from plan.planfile import ROOT, file_sha256, load_plan, plan_sha256, planned_order, problems

SUITES = ("pilot", "ab", "aa", "probe")
# Error codes that are an answer to the request of a probe.
REFUSALS = ("ValidationException", "ModelErrorException")

# Written for the probe; not from any task set.
PROBE_TASK = {
    "service": "example-service",
    "summary": "example-service: two measurements above baseline for 10 minutes",
    "x_01": 0.1, "x_02": 0.2, "x_03": -0.1, "x_04": 0.0, "x_05": 0.3,
    "x_06": 4.0, "x_07": 0.1, "x_08": -0.2, "x_09": 0.2, "x_10": -3.0,
}


def config_hash(plan: dict) -> str:
    """Hash of what decides an answer: model, inference parameters, both prompts and the task fields."""
    config = {
        "model": plan["model"]["model_id"],
        "inference": plan["model"]["inference"],
        "prompts": {arm: prompting.prompt_sha256(arm) for arm in prompting.ARMS},
        "fields": prompting.FIELDS,
    }
    return hashlib.sha256(json.dumps(config, sort_keys=True).encode()).hexdigest()


def attempts_for(suite: str, plan: dict, tasks: dict[str, dict]) -> list[Attempt]:
    order = planned_order(plan, tasks)

    def attempt(position, trial_no, arms):
        payload = {
            "task": tasks[order[position]],
            "taskset_sha256": plan["taskset"]["taskset_sha256"],
            # Even positions ask A first, odd positions B first.
            "call_order": arms if position % 2 == 0 else arms[::-1],
        }
        return Attempt(order[position], trial_no, arms, payload)

    positions = range(len(order))
    if suite == "pilot":
        trials = range(1, plan["pilot"]["trials_per_task"] + 1)
        return [attempt(i, t, ("A", "B")) for i in positions for t in trials]
    if suite == "ab":
        return [attempt(i, 1, ("A", "B")) for i in positions]
    if suite == "aa":
        return [attempt(i, t, ("A",)) for t in (1, 2) for i in positions]
    raise ValueError(f"no attempts for suite {suite}")


def make_handler(plan: dict, grader: Grader):
    model, inference = plan["model"]["model_id"], plan["model"]["inference"]

    def handle(attempt, call):
        task = attempt.payload["task"]
        rows = []
        for arm in attempt.payload["call_order"]:
            response = call(**prompting.request(arm, task, model, inference))
            rows.append(grade_response(grader, attempt.task_id, arm, response))
        return rows

    return handle


def make_stop(plan: dict, order: list[str]):
    look_every = plan["stopping_rule"]["look_every_tasks"]
    return lambda rows: replay(rows, order, look_every)["decision"] != "continue"


def run_measured(suite: str, plan: dict, taskset_dir, open_queue) -> int:
    """`open_queue(suite, plan_hash, config_hash, max_calls)` returns the Queue; nothing is called before."""
    found = problems(plan, taskset_dir)
    # evals.baseline refuses a wrong hash only when it runs, which may be after the live calls.
    if plan["baseline"]["rules_sha256"] != file_sha256(RULES_FILE):
        found.append(f"rules_sha256 of the file is {file_sha256(RULES_FILE)}")
    if found:
        print("refused, the plan is not ready:\n" + "\n".join(found), file=sys.stderr)
        return EXIT_REFUSED
    split = plan["pilot" if suite == "pilot" else "aa" if suite == "aa" else "primary_comparison"]["split"]
    tasks = load_tasks(taskset_dir, split)
    attempts = attempts_for(suite, plan, tasks)
    calls = sum(len(a.arms) for a in attempts)
    if calls > plan["call_cap"][suite]:
        print(f"refused: {calls} calls planned, the plan allows {plan['call_cap'][suite]}", file=sys.stderr)
        return EXIT_REFUSED
    grader = Grader(taskset_dir, tasks, plan["taskset"]["label_field"])
    queue = open_queue(suite, plan_sha256(plan), config_hash(plan), 1 if suite == "aa" else 2)
    stop = make_stop(plan, planned_order(plan, tasks)) if suite == "ab" else None
    return queue.run(attempts, make_handler(plan, grader), stop)


def probe_requests(plan: dict) -> dict[str, dict]:
    """Four fixed requests on a made-up incident. Names are the detail files."""
    base = prompting.request("A", PROBE_TASK, plan["model"]["model_id"], plan["model"]["inference"])
    incident = prompting.task_json(PROBE_TASK)

    def with_tool(question, name, description, properties, choice, max_tokens):
        schema = {"type": "object", "properties": properties, "required": list(properties)}
        spec = {"name": name, "description": description, "inputSchema": {"json": schema}}
        return {
            "modelId": base["modelId"],
            "messages": [{"role": "user", "content": [{"text": question}]}],
            "inferenceConfig": {**base["inferenceConfig"], "maxTokens": max_tokens},
            "toolConfig": {"tools": [{"toolSpec": spec}], "toolChoice": choice},
        }

    return {
        "answer": base,
        "logprobs": {**base, "additionalModelRequestFields": {"logprobs": True, "top_logprobs": 5}},
        "tool-forced": with_tool(
            f"Classify this incident of a cloud service:\n{incident}", "report_fault",
            "Reports the fault class of the incident.",
            {"fault_class": {"type": "string", "enum": list(prompting.CLASSES)}},
            {"tool": {"name": "report_fault"}}, 200),
        "tool-free": with_tool(
            "What was the mean queue lag of the service example-service in the last hour? "
            "Use the tool when you need data.", "query_metric",
            "Returns the mean of one metric of one service over the last hours.",
            {"service": {"type": "string"}, "metric": {"type": "string"}, "hours": {"type": "integer"}},
            {"auto": {}}, 300),
    }


def run_probe(plan: dict, open_queue) -> int:
    """Four calls, no result rows. A refused request is an answer of the probe, so it is saved too."""
    requests = probe_requests(plan)
    if len(requests) != plan["call_cap"]["probe"]:
        raise ValueError("the probe has a fixed number of calls")
    # The probe runs before the tag, so it carries no plan hash.
    queue = open_queue("probe", None, config_hash(plan), 1)
    attempts = [Attempt(f"probe-{name}", 1, ("probe",), {"name": name}) for name in requests]

    def handle(attempt, call):
        name = attempt.payload["name"]
        try:
            response = call(**requests[name])
            result = {"response": {k: v for k, v in response.items() if k != "ResponseMetadata"}}
        except ModelCallError as error:
            # A throttle or an outage says nothing about the request. Saved, it could not be replaced:
            # the attempt stays open and a resume asks again.
            if not any(code in str(error) for code in REFUSALS):
                raise
            result = {"error": str(error)}
        queue.save_detail(name, {"request": requests[name], **result})
        return []

    return queue.run(attempts, handle)


def run_suite(suite: str, plan: dict, taskset_dir, open_queue) -> int:
    if suite == "probe":
        return run_probe(plan, open_queue)
    return run_measured(suite, plan, taskset_dir, open_queue)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="run_live.sh", description=__doc__)
    parser.add_argument("suite", choices=SUITES)
    parser.add_argument("--resume", metavar="RUN_ID")
    args = parser.parse_args(argv)
    plan = load_plan()

    def open_queue(suite, plan_hash, conf_hash, max_calls):
        return Queue.from_env(suite, args.resume, plan_hash, conf_hash, max_calls_per_attempt=max_calls)

    try:
        return run_suite(args.suite, plan, Path(ROOT / plan["taskset"]["path"]), open_queue)
    except QueueError as error:
        print(f"{type(error).__name__}: {error}", file=sys.stderr)
        return error.exit_code


if __name__ == "__main__":
    sys.exit(main())
