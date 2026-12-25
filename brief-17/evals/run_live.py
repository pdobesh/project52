"""Live suites of Brief 17: scoreboard and prompt-dev-NN. Every model call goes through evalqueue."""
import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.append(str(ROOT / "plan"))

import planfile  # noqa: E402

from evals import grading, prompting  # noqa: E402

LOCK_PATH = ROOT / "evals" / "prompt-lock.json"
TASKSET_ID = "triage-llm-v1"
REFUSED, CAP = 2, 3  # exit codes of the live-call contract
PLAN_TAG, PLAN_IN_REPO = "plan-b17-v1", "brief-17/plan/release-plan-v1.yaml"
LABEL_GUARD_TAG = "plan-b18-v1"  # guards the labels of the test split until Brief 18 has fixed its plan


class Refuse(Exception):
    def __init__(self, message, code=REFUSED):
        super().__init__(message)
        self.code = code


def _show_of_tag(tag, path, runner):
    """File content at a tag; the shallow checkout of evals-live.yml has no tags, so fetch it once."""
    git = ["git", "-C", str(ROOT.parent)]
    show = git + ["show", f"{tag}:{path}"]
    done = runner(show, capture_output=True, timeout=60)
    if done.returncode != 0:
        runner(git + ["fetch", "--quiet", "--depth=1", "origin", f"+refs/tags/{tag}:refs/tags/{tag}"],
               capture_output=True, timeout=120)
        done = runner(show, capture_output=True, timeout=60)
    if done.returncode != 0:
        raise Refuse(f"tag {tag} is missing: no live call before it")
    return done.stdout


def check_tags(suite, plan, runner=subprocess.run) -> None:
    """The plan must be the tagged one; the scoreboard also waits for the tag of Brief 18."""
    tagged = json.loads(_show_of_tag(PLAN_TAG, PLAN_IN_REPO, runner).decode("utf-8"))
    if planfile.plan_sha256(tagged) != planfile.plan_sha256(plan):
        raise Refuse(f"the release plan differs from the one of tag {PLAN_TAG}")
    if suite == "scoreboard":
        _show_of_tag(LABEL_GUARD_TAG, "brief-18/BRIEF.md", runner)


def suite_setup(suite: str, plan: dict, lock_path) -> tuple[str, str, int, str]:
    """(prompt name, split, trials, arm) of a suite."""
    selection = plan["prompt_selection"]
    match = re.fullmatch(r"prompt-dev-([0-9]{2})", suite)
    if match:
        number = int(match[1])
        if number > selection["max_iterations"]:
            raise Refuse("no such prompt iteration")
        name = f"prompt-{max(number, 1):02d}"
        if not (prompting.PROMPT_DIR / f"{name}.txt").is_file():
            raise Refuse(f"{name}.txt does not exist")
        return name, selection["split"], selection["trials"], name
    if suite != "scoreboard":
        raise Refuse("suite must be scoreboard or prompt-dev-NN")
    if not Path(lock_path).is_file():
        raise Refuse("prompt-lock.json does not exist: select a prompt first")
    lock = json.loads(Path(lock_path).read_text(encoding="utf-8"))
    name = lock["prompt"]
    if lock["config_hash"] != prompting.config_hash(name, plan):
        raise Refuse("config_hash differs from prompt-lock.json")
    if not lock["tuning_finished"]:
        raise Refuse("prompt tuning is not finished by the rule of the plan")
    return name, "test", plan["scoreboard"]["trials"], "llm"


def make_handler(suite, name, arm, split, plan, grader):
    from evalqueue import ModelCallError, nova_lite_cost

    def handle(attempt, call):
        try:
            response = call(**prompting.request(name, attempt.payload["task"], plan))
        except ModelCallError as error:
            # Nova can fail the whole call when the model writes a broken tool use. That is an
            # unparsable answer (a wrong row); at temperature 0 a resume would only meet it again.
            if "ModelErrorException" not in str(error):
                raise
            response = {"usage": {"inputTokens": 0, "outputTokens": 0}}  # none is returned
        answer = prompting.parse_answer(response, plan["nova_lite"]["tool"])
        correct = grader.is_correct(attempt.task_id, answer)
        usage = response["usage"]
        latency = response.get("metrics", {}).get("latencyMs")
        rows = [{
            "arm": arm,
            "outcome": "correct" if correct else ("no_answer" if answer is None else "wrong"),
            "is_correct": correct,
            "violation": answer is None,
            "input_tokens": usage["inputTokens"],
            "output_tokens": usage["outputTokens"],
            "cost_usd": nova_lite_cost(usage["inputTokens"], usage["outputTokens"]),
            "latency_ms": None if latency is None else float(latency),
        }]
        if suite == "scoreboard":
            rows.append({"arm": arm, "split": split, "pred": answer or "abstain", "p": None, "p_max": None})
        return rows

    return handle


def run_suite(suite, plan, taskset_dir, open_queue, lock_path=LOCK_PATH) -> int:
    """`open_queue(suite, plan_hash, config_hash)` returns the Queue; nothing is called before."""
    from evalqueue import Attempt

    found = planfile.problems(plan, taskset_dir, TASKSET_ID)
    if found:
        raise Refuse("the plan is not ready:\n" + "\n".join(found))
    name, split, trials, arm = suite_setup(suite, plan, lock_path)
    tasks = grading.load_tasks(taskset_dir, split)
    order = planfile.planned_order(plan, tasks)
    if suite == "prompt-dev-00":
        order = order[: plan["prompt_selection"]["smoke"]["tasks"]]
    payload = plan["tasksets"][TASKSET_ID]["taskset_sha256"]
    attempts = [Attempt(t, trial, (arm,), {"task": tasks[t], "taskset_sha256": payload})
                for t in order for trial in range(1, trials + 1)]
    grader = grading.Grader(taskset_dir, order)
    queue = open_queue(suite, planfile.plan_sha256(plan), prompting.config_hash(name, plan))
    if suite.startswith("prompt-dev-") and suite != "prompt-dev-00" and not queue.resume:
        reserve = plan["prompt_selection"]["reserve_calls_after_an_iteration"]
        if plan["call_cap"]["total"] - queue.backend.calls_used() - len(attempts) < reserve:
            raise Refuse("the iteration would use the calls reserved for the scoreboard", CAP)
    return queue.run(attempts, make_handler(suite, name, arm, split, plan, grader))


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="run_live.sh", description=__doc__)
    parser.add_argument("suite")
    parser.add_argument("--resume", metavar="RUN_ID")
    args = parser.parse_args(argv)
    from evalqueue import Queue, QueueError

    plan = planfile.load_plan()

    def open_queue(suite, plan_hash, config_hash):
        return Queue.from_env(suite, args.resume, plan_hash, config_hash, max_calls_per_attempt=1)

    try:
        check_tags(args.suite, plan)
        return run_suite(args.suite, plan, ROOT / plan["tasksets"][TASKSET_ID]["path"], open_queue)
    except Refuse as error:
        print(f"refused: {error}", file=sys.stderr)
        return error.code
    except QueueError as error:
        print(f"{type(error).__name__}: {error}", file=sys.stderr)
        return error.exit_code


if __name__ == "__main__":
    sys.exit(main())
