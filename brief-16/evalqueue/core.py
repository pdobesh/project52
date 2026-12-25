"""The queue for live model calls. Rules: brief-16/contracts/live-call-contract-v1.md."""

from __future__ import annotations

import hashlib
import json
import re
import sys
import traceback
from dataclasses import dataclass, field

from .base import (
    CALL_TIMEOUT_S,
    EXIT_DONE,
    EXIT_ERROR,
    HEX64,
    JOB_CALLS,
    LEASE_MARGIN_S,
    MODEL_ID,
    SUITE_ID,
    AttemptCapExceeded,
    CapReached,
    JobLimit,
    LeaseLost,
    ObjectExists,
    QueueError,
    Refused,
    mask,
    private_text,
    utc,
)
from .rows import check_row, dump, is_prediction

REQUEST_FIELDS = {"modelId", "messages", "system", "inferenceConfig", "toolConfig", "additionalModelRequestFields"}
ADDED_BY_QUEUE = {"run_id", "suite_id", "task_id", "trial_no", "source", "plan_sha256", "config_hash", "occurred_at"}


@dataclass(frozen=True)
class Attempt:
    """The smallest unit that a resume repeats. `payload` is for the script; the queue never stores it.

    `payload["taskset_sha256"]` is the default of that field in the result rows.
    """

    task_id: str
    trial_no: int
    arms: tuple[str, ...]
    payload: dict = field(default_factory=dict, compare=False, repr=False)

    def __post_init__(self):
        object.__setattr__(self, "arms", tuple(self.arms))
        if not self.task_id or not self.arms or len(set(self.arms)) != len(self.arms):
            raise Refused("an attempt needs a task_id and different arms")
        if isinstance(self.trial_no, bool) or not isinstance(self.trial_no, int) or self.trial_no < 1:
            raise Refused("trial_no starts at 1")

    def object_name(self, suite_id: str) -> str:
        key = json.dumps([suite_id, self.task_id, self.trial_no, list(self.arms)], separators=(",", ":"))
        return f"attempts/{hashlib.sha256(key.encode()).hexdigest()}.ndjson"


class Queue:
    """Calls the model for one suite of one run.

    `backend` carries the run settings, the clock and the storage: `evalqueue.aws.AwsBackend` in the workflow,
    `evalqueue.fake.FakeBackend` everywhere else.
    """

    def __init__(self, suite_id, backend, plan_sha256, config_hash, max_calls_per_attempt=1, resume=False):
        settings = backend.settings
        match = SUITE_ID.fullmatch(suite_id)
        if not match or int(match[1]) != settings.brief:
            raise Refused("suite_id must be b<NN>-<suite> of the same brief as the run")
        if plan_sha256 is not None and not HEX64.fullmatch(plan_sha256):
            raise Refused("plan_sha256 must have 64 hex characters")
        if not isinstance(config_hash, str) or not re.fullmatch(r"[0-9a-f]{8,64}", config_hash):
            raise Refused("config_hash must have 8 to 64 hex characters")
        if max_calls_per_attempt < 1:
            raise Refused("max_calls_per_attempt starts at 1")
        self.suite_id, self.backend, self.settings = suite_id, backend, settings
        self.plan_sha256, self.config_hash = plan_sha256, config_hash
        self.max_calls, self.resume = max_calls_per_attempt, resume
        self.is_probe = suite_id.endswith("-probe")
        self.interval = 60 / settings.rpm_cap
        # A process cannot know when the one before it called, so its first call waits too.
        self._last_call = backend.clock.monotonic()
        self._job_calls = 0
        self._opened = False

    @classmethod
    def from_env(cls, suite, resume, plan_sha256, config_hash, max_calls_per_attempt=1):
        """Queue for `run_live.sh <suite> [--resume <run_id>]` inside evals-live.yml.

        `resume` is the run ID after --resume, or None.
        """
        from .aws import AwsBackend

        backend = AwsBackend.from_env()
        if resume and resume != backend.settings.run_id:
            raise Refused("--resume names another run than EVALQ_RUN_ID")
        suite_id = f"b{backend.settings.brief}-{suite}"
        return cls(suite_id, backend, plan_sha256, config_hash, max_calls_per_attempt, resume=bool(resume))

    # Running

    def run(self, attempts, handle, stop=None) -> int:
        """Run the attempts in the given order and return the exit code of the script.

        handle(attempt, call) returns the result rows; stop(all_rows) sees the eval-result-v1 rows of the attempts
        so far in the given order, stored ones included, so a resumed run decides like an uninterrupted one.
        """
        try:
            self._run(list(attempts), handle, stop)
            return EXIT_DONE
        except QueueError as error:
            print(f"evalqueue: {type(error).__name__}: {error}", file=sys.stderr)
            return error.exit_code
        except Exception as error:
            # The message of a foreign error can hold an answer of the model, and the job log is public.
            place = traceback.extract_tb(error.__traceback__)[-1]
            name = re.split(r"[\\/]", place.filename)[-1]
            print(f"evalqueue: {type(error).__name__} in {mask(name)}:{place.lineno}", file=sys.stderr)
            return EXIT_ERROR

    def _run(self, attempts, handle, stop) -> None:
        names = self._plan_names(attempts)
        self._open_run()
        stored = set(self.backend.list_names("attempts/"))
        if stored - set(names):
            raise Refused("the run holds attempts that this suite does not plan")
        rows, finished, stopped = [], 0, False
        for attempt, name in zip(attempts, names):
            if name in stored:
                new = self._stored_rows(attempt, name)
            else:
                new = self._run_attempt(attempt, name, handle)
            finished += 1
            rows += [row for row in new if not is_prediction(row)]
            if stop is not None and stop(list(rows)):
                stopped = True
                break
        self._put_same(
            "finished.json",
            dump({"attempts": finished, "planned": len(attempts), "rows": len(rows), "stopped_by_rule": stopped}),
        )

    def _plan_names(self, attempts) -> list[str]:
        seen = set()
        for attempt in attempts:
            for arm in attempt.arms:
                key = (attempt.task_id, attempt.trial_no, arm)
                if key in seen:
                    raise Refused("two attempts would write the same task_id, arm and trial_no")
                seen.add(key)
        return [attempt.object_name(self.suite_id) for attempt in attempts]

    def _open_run(self) -> None:
        """Write run.json, or compare it. A resume with another plan or configuration ends here, before any call."""
        if self._opened:
            return
        header = {
            "schema": "evalqueue-run/v1",
            "run_id": self.settings.run_id,
            "suite_id": self.suite_id,
            "plan_sha256": self.plan_sha256,
            "config_hash": self.config_hash,
        }
        if self.resume:
            found = self.backend.get("run.json")
            if found is None:
                raise Refused("nothing to resume: the run has no run.json")
            old = json.loads(found)
            different = [name for name in header if old.get(name) != header[name]]
            if different:
                raise Refused(f"cannot resume: {', '.join(different)} differs from the first start")
        else:
            try:
                self.backend.put_once("run.json", dump(header).encode() + b"\n")
            except ObjectExists:
                raise Refused("the run exists already: resume it or start a new one") from None
        self._opened = True

    # One attempt

    def _run_attempt(self, attempt, name, handle) -> list[dict]:
        self._check_it_fits()
        calls = 0
        halted = None

        def call(**request):
            nonlocal calls, halted
            # A stop is final for the attempt, also when the script catches the exception.
            if halted:
                raise halted
            self._check_request(request)
            if calls >= self.max_calls:
                raise AttemptCapExceeded(f"more than {self.max_calls} call(s) in one attempt")
            try:
                self._before_call()
            except QueueError as error:
                halted = error
                raise
            calls += 1
            return self.backend.converse(**{**request, "modelId": MODEL_ID})

        rows = handle(attempt, call)
        if halted:
            raise halted
        return self._store(attempt, name, rows)

    def _check_it_fits(self) -> None:
        """Start an attempt only if all its calls fit into the job and into the cap of the brief."""
        if self._job_calls + self.max_calls > JOB_CALLS:
            raise JobLimit(f"the job is at its limit of {JOB_CALLS} calls: start again with --resume")
        worst = self.interval + self.max_calls * max(self.interval, CALL_TIMEOUT_S)
        if self._seconds_to_deadline() < worst:
            raise JobLimit("the time of the job is used up: start again with --resume")
        if self.backend.calls_used() + self.max_calls > self.settings.call_cap:
            raise CapReached(f"the next attempt does not fit into the cap of {self.settings.call_cap} calls")

    def _before_call(self) -> None:
        """Pace, time, lease, count, in this order: nothing slow may come between the lease check and the call."""
        clock = self.backend.clock
        wait = self._last_call + self.interval - clock.monotonic()
        while wait > 0:
            clock.sleep(wait)
            wait = self._last_call + self.interval - clock.monotonic()
        if self._job_calls >= JOB_CALLS or self._seconds_to_deadline() < CALL_TIMEOUT_S:
            raise JobLimit("the limit of the job is reached: start again with --resume")
        if self.backend.lease_seconds_left() < LEASE_MARGIN_S:
            raise LeaseLost("this job does not hold the lease (any more)")
        self.backend.count_call()
        self._job_calls += 1
        self._last_call = clock.monotonic()

    def _seconds_to_deadline(self) -> float:
        return (self.settings.deadline - self.backend.clock.now()).total_seconds()

    @staticmethod
    def _check_request(request) -> None:
        if request.get("modelId", MODEL_ID) != MODEL_ID:
            raise Refused(f"only the model {MODEL_ID} is allowed")
        if set(request) - REQUEST_FIELDS:
            raise Refused(f"only these request fields are allowed: {', '.join(sorted(REQUEST_FIELDS))}")

    # Storage

    def _store(self, attempt, name, rows) -> list[dict]:
        occurred_at = utc(self.backend.clock.now())
        full = [self._full_row(attempt, row, occurred_at) for row in rows or []]
        self._check_rows(attempt, full)
        body = "".join(dump(row) + "\n" for row in full)
        self._put_same(name, body, newline=False)
        # Read back from the text, so that a stop rule sees the same values now and after a resume.
        return [json.loads(line) for line in body.splitlines()]

    def _full_row(self, attempt, row, occurred_at) -> dict:
        if set(row) & ADDED_BY_QUEUE:
            raise Refused("the queue fills in IDs, source, plan and config hash and time itself")
        common = {
            "run_id": self.settings.run_id,
            "task_id": attempt.task_id,
            "trial_no": attempt.trial_no,
            "config_hash": self.config_hash,
            "taskset_sha256": attempt.payload.get("taskset_sha256"),
        }
        if is_prediction(row):
            return {**common, "model_id": MODEL_ID, "artefact_sha256": None, **row}
        return {
            **common,
            "suite_id": self.suite_id,
            "source": "measured",
            "plan_sha256": self.plan_sha256,
            "synthetic": True,
            "occurred_at": occurred_at,
            **row,
        }

    def _check_rows(self, attempt, rows) -> None:
        for row in rows:
            check_row(row)
        results = [row["arm"] for row in rows if not is_prediction(row)]
        predictions = [row["arm"] for row in rows if is_prediction(row)]
        wanted = [] if self.is_probe else sorted(attempt.arms)
        if sorted(results) != wanted:
            raise Refused("an attempt needs exactly one result row for each of its arms (none in a probe)")
        if len(set(predictions)) != len(predictions):
            raise Refused("an attempt has two predictions for one arm")

    def _stored_rows(self, attempt, name) -> list[dict]:
        rows = [json.loads(line) for line in (self.backend.get(name) or b"").decode().splitlines()]
        self._check_rows(attempt, rows)
        for row in rows:
            same = row["run_id"] == self.settings.run_id and row["task_id"] == attempt.task_id
            if not same or row["trial_no"] != attempt.trial_no or row["config_hash"] != self.config_hash:
                raise Refused("a stored attempt does not belong to this run")
            if not is_prediction(row) and row["plan_sha256"] != self.plan_sha256:
                raise Refused("a stored attempt has another plan_sha256")
        return rows

    def _put_same(self, name, text, newline=True) -> None:
        """Write once. The same bytes again are fine: a repeated request after a lost answer."""
        body = (text + "\n" if newline else text).encode()
        try:
            self.backend.put_once(name, body)
        except ObjectExists:
            if self.backend.get(name) != body:
                raise

    def save_detail(self, name: str, obj) -> None:
        """Keep one JSON object under detail/. Only the suite `probe`: its fixtures are answers to fixed prompts."""
        if not self.is_probe:
            raise Refused("only a probe suite may store details: they can hold text of the model")
        if not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,60}", name):
            raise Refused("a detail name has lower-case letters, digits, - and _")
        if isinstance(obj, dict):
            obj = {key: value for key, value in obj.items() if key != "ResponseMetadata"}
        text = json.dumps(obj, sort_keys=True, indent=2, ensure_ascii=False, allow_nan=False)
        if private_text(text):
            raise Refused("the detail holds an ARN or an account ID")
        self._open_run()
        self._put_same(f"detail/{name}.json", text)
