"""Runs every suite against the stand-in of the queue: made-up tasks, labels and answers, no AWS.

    python -m evals.dry_run

Nothing it prints is a result. The files go to a temporary folder that is deleted at the end.
"""
import copy
import hashlib
import json
import random
import re
import sys
import tempfile
from pathlib import Path

from analysis.planned import analyse_aa, analyse_ab, analyse_pilot
from evalqueue import Queue
from evalqueue.fake import FakeBackend
from evals import baseline, prompting, run_live
from evals.grading import load_tasks
from plan.planfile import file_sha256, load_plan, planned_order


def _class_of(x_01: str) -> str:
    """The made-up truth: a digest of the digits of x_01. It has nothing to do with the real task set."""
    return prompting.CLASSES[hashlib.sha256(x_01.encode()).digest()[0] % len(prompting.CLASSES)]


def write_taskset(folder, development=60, test=200) -> Path:
    folder = Path(folder)
    rng = random.Random(16)
    tasks, labels = [], []
    for index in range(development + test):
        task_id = hashlib.sha256(f"dry-run/task/{index}".encode()).hexdigest()[:16]
        task = {
            "task_id": task_id,
            "group_id": hashlib.sha256(f"dry-run/group/{index}".encode()).hexdigest()[:16],
            "variant_no": 1,
            "split": "development" if index < development else "test",
            "service": "example-service",
            "ts": "2027-01-04T08:15:00Z",
            "summary": "example-service: made-up incident",
        }
        task.update({f"x_{i:02d}": round(rng.gauss(0, 1), 6) for i in range(1, 11)})
        task.update({f"f_{i:02d}": round(rng.gauss(0, 1), 6) for i in range(1, 7)})
        tasks.append(task)
        labels.append({"task_id": task_id, "label_observed": _class_of(f"{task['x_01']:.6f}")})
    sums = ""
    for name, rows in (("labels.ndjson", labels), ("tasks.ndjson", tasks)):
        body = "".join(json.dumps(row, sort_keys=True) + "\n" for row in rows).encode()
        (folder / name).write_bytes(body)
        sums += f"{hashlib.sha256(body).hexdigest()}  {name}\n"
    (folder / "SHA256SUMS").write_bytes(sums.encode())
    return folder


def filled_plan(folder) -> dict:
    """A copy of the plan with the hashes of the made-up task set, so that the suites may start."""
    plan = copy.deepcopy(load_plan())
    plan["taskset"]["taskset_sha256"] = file_sha256(Path(folder) / "SHA256SUMS")
    plan["baseline"]["rules_sha256"] = file_sha256(baseline.RULES_FILE)
    return plan


def fake_model(pass_a=60, pass_b=85, unparsable=4):
    """Answers correctly for a fixed percentage of tasks per prompt, chosen by a digest of the task."""

    def respond(request):
        text = request["messages"][0]["content"][0]["text"]
        if "toolConfig" in request:
            tool = request["toolConfig"]["tools"][0]["toolSpec"]["name"]
            content = [{"toolUse": {"toolUseId": "made-up", "name": tool, "input": {}}}]
        else:
            x_01 = re.search(r'"x_01": (-?[0-9.]+)', text).group(1)
            draw = hashlib.sha256(f"draw/{x_01}".encode()).digest()
            share = pass_b if prompting.BLOCK_START in text else pass_a
            name = _class_of(x_01)
            if draw[0] * 100 / 256 >= share:
                name = next(c for c in prompting.CLASSES if c != name)
            answer = json.dumps({"fault_class": name})
            content = [{"text": f"```json\n{answer}\n```" if draw[1] * 100 / 256 < unparsable else answer}]
        return {
            "output": {"message": {"role": "assistant", "content": content}},
            "stopReason": "end_turn",
            "usage": {"inputTokens": len(text) // 4, "outputTokens": 12},
            "metrics": {"latencyMs": 400},
        }

    return respond


def stored_rows(backend) -> list[dict]:
    return [
        json.loads(line)
        for name in backend.list_names("attempts/")
        for line in backend.get(name).decode().splitlines()
    ]


def opener(backend, resume=False):
    def open_queue(suite, plan_hash, conf_hash, max_calls):
        return Queue(f"b16-{suite}", backend, plan_hash, conf_hash, max_calls, resume=resume)

    return open_queue


def main() -> int:
    print("DRY RUN: made-up tasks and answers, no result")
    with tempfile.TemporaryDirectory() as name:
        folder = write_taskset(name)
        plan = filled_plan(folder)
        order = planned_order(plan, load_tasks(folder, "test"))
        for suite in run_live.SUITES:
            backend = FakeBackend(fake_model())
            code = run_live.run_suite(suite, plan, folder, opener(backend))
            if code:
                return code
            rows = stored_rows(backend)
            line = f"{suite}: {backend.budget['calls']} calls, {len(rows)} rows"
            if suite == "ab":
                rules = baseline.rule_rows(plan, folder, lambda x: "queue_lag",
                                           "b16-20270113T220000Z-5e6f7a8b", "2027-01-13T22:00:00Z")
                line += f", {json.dumps(analyse_ab(plan, rows, order, rules)['primary'])}"
            elif suite == "aa":
                line += f", {json.dumps(analyse_aa(plan, rows, order)['disagreement'])}"
            elif suite == "pilot":
                line += f", disagreement share {analyse_pilot(plan, rows)['disagreement_share']}"
            print(line)
    return 0


if __name__ == "__main__":
    sys.exit(main())
