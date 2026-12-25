"""Run the cases of the live-call contract without AWS. Every brief calls this in its ci/offline.sh:

    PYTHONPATH=../brief-16 python -m evalqueue.contract

Standard library only. `run_cases(make_queue)` checks another queue with the same constructor as `Queue`.
"""

from __future__ import annotations

import contextlib
import io
import json
import sys
from pathlib import Path

from .core import Attempt, Queue
from .fake import FakeBackend

CASES = Path(__file__).resolve().parents[1] / "contracts" / "live-call-cases-v1.json"
RESPONSE = {
    "output": {"message": {"role": "assistant", "content": [{"text": "stub"}]}},
    "stopReason": "end_turn",
    "usage": {"inputTokens": 10, "outputTokens": 2, "totalTokens": 12},
}


class _Crash(Exception):
    pass


def _handler(step: dict):
    """Scripted attempt: some calls, then one row per arm. `crash_in` breaks off after the calls of that attempt."""

    def handle(attempt, call):
        for _ in range(attempt.payload["calls"]):
            call(messages=[{"role": "user", "content": [{"text": "stub"}]}])
        if step.get("crash_in") == attempt.task_id:
            raise _Crash
        return [
            {
                "arm": arm,
                "outcome": "wrong",
                "is_correct": False,
                "violation": False,
                "input_tokens": 10,
                "output_tokens": 2,
                "cost_usd": "0.000001",
                "latency_ms": 1.0,
            }
            for arm in attempt.payload.get("rows_for", attempt.arms)
        ]

    return handle


def run_case(case: dict, make_queue=Queue) -> list[str]:
    """Problems found; an empty list means that the case holds."""
    problems = []
    store, budget = {}, {"calls": case.get("used", 0)}
    for number, step in enumerate(case["steps"], start=1):
        lose_after = step.get("lose_lease_after_calls")
        backend = None

        def respond(_request):
            if lose_after is not None and len(backend.requests) >= lose_after:
                backend.lose_lease()
            return RESPONSE

        backend = FakeBackend(
            respond,
            holder=f"job-{number}",
            call_cap=case.get("call_cap"),
            minutes=step.get("minutes", 300),
            store=store,
            budget=budget,
        )
        if lose_after == 0:
            backend.lose_lease()
        counted_before = budget["calls"]
        attempts = [
            Attempt(item["task_id"], item["trial_no"], tuple(item["arms"]), item) for item in case["attempts"]
        ]
        with contextlib.redirect_stderr(io.StringIO()):
            queue = make_queue(
                case["suite_id"],
                backend,
                step.get("plan_sha256", "a" * 64),
                step.get("config_hash", "c0ffee11"),
                case.get("max_calls_per_attempt", 1),
                resume=step.get("resume", False),
            )
            code = queue.run(attempts, _handler(step))
        files = [body for name, body in store.items() if name.startswith("attempts/")]
        got = {
            "exit_code": code,
            "calls_sent": len(backend.requests),
            "calls_counted": budget["calls"] - counted_before,
            "stored_attempts": len(files),
            "stored_rows": sum(len(body.splitlines()) for body in files),
        }
        for name, value in step["expect"].items():
            if got[name] != value:
                problems.append(f"{case['id']}, step {number}: {name} is {got[name]}, expected {value}")
    return problems


def run_cases(make_queue=Queue, path: Path = CASES) -> list[str]:
    cases = json.loads(Path(path).read_text(encoding="utf-8"))["cases"]
    return [problem for case in cases for problem in run_case(case, make_queue)]


def main() -> int:
    problems = run_cases()
    for problem in problems:
        print(problem, file=sys.stderr)
    count = len(json.loads(CASES.read_text(encoding="utf-8"))["cases"])
    print(f"live-call contract: {count} cases, {len(problems)} problem(s)")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
