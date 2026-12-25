"""Stand-in for AWS: same interface as `evalqueue.aws.AwsBackend`, everything in memory, no boto3, no real waiting.

    queue = Queue("b16-ab", FakeBackend(lambda request: {...}), plan_sha256, config_hash, 2)

`responses` gets the keyword arguments of one Converse call and returns the response, or raises ModelCallError.
For a resume pass the same `store` and `budget` to a second FakeBackend and `resume=True` to the Queue.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from .base import (
    BRIEF_CAPS,
    JOB_MINUTES,
    LEASE_SECONDS,
    MAX_RPM,
    BackendError,
    CapReached,
    ObjectExists,
    RunSettings,
)
from .lease import LeaseClient

START = datetime(2027, 1, 13, 22, 0, 0, tzinfo=timezone.utc)


class FakeClock:
    """Time moves only by sleep() or advance()."""

    def __init__(self, start: datetime = START):
        self.start, self.seconds = start, 0.0
        self.on_advance = None

    def now(self) -> datetime:
        return self.start + timedelta(seconds=self.seconds)

    def monotonic(self) -> float:
        return self.seconds

    def advance(self, seconds: float) -> None:
        self.seconds += seconds
        if self.on_advance:
            self.on_advance()

    sleep = advance


class FakeLeaseStore:
    def __init__(self):
        self.item: tuple[str, int] | None = None
        self.fail = False

    def _reach(self):
        if self.fail:
            raise BackendError("the lock table does not answer")

    def take(self, holder, now, expires_at) -> bool:
        self._reach()
        if self.item and self.item[0] != holder and self.item[1] >= now:
            return False
        self.item = (holder, expires_at)
        return True

    def renew(self, holder, expires_at) -> bool:
        self._reach()
        if not self.item or self.item[0] != holder:
            return False
        self.item = (holder, expires_at)
        return True

    def release(self, holder) -> bool:
        self._reach()
        if not self.item or self.item[0] != holder:
            return False
        self.item = None
        return True

    def read(self):
        self._reach()
        return self.item


class FakeBackend:
    """`requests` holds what was sent, `sent_at` when, `budget["calls"]` what was counted, `store` the objects."""

    def __init__(
        self,
        responses,
        *,
        run_id="b16-20270113T220000Z-5e6f7a8b",
        holder="fake-job",
        call_cap=None,
        rpm_cap=MAX_RPM,
        minutes=JOB_MINUTES,
        used=0,
        latency_s=1.0,
        clock=None,
        store=None,
        budget=None,
        lease_store=None,
        keep_lease=True,
    ):
        self.clock = clock or FakeClock()
        brief = int(run_id[1:3]) if run_id[1:3].isdigit() else 0
        self.settings = RunSettings(
            run_id=run_id,
            holder=holder,
            call_cap=BRIEF_CAPS.get(brief, 0) if call_cap is None else call_cap,
            deadline=self.clock.now() + timedelta(minutes=minutes),
            rpm_cap=rpm_cap,
        )
        self.responses, self.latency_s = responses, latency_s
        self.store: dict[str, bytes] = {} if store is None else store
        self.budget = {"calls": used} if budget is None else budget
        self.requests: list[dict] = []
        self.sent_at: list[float] = []
        self.lease = LeaseClient(lease_store or FakeLeaseStore(), holder, self.clock)
        # The workflow renews the lease in the background; here it is renewed whenever the clock moves.
        self.keep_lease = keep_lease
        self.lease.take()

    def lose_lease(self) -> None:
        """Another job holds the lease from now on."""
        self.keep_lease = False
        self.lease.store.item = ("another-job", int(self.clock.now().timestamp()) + LEASE_SECONDS)

    def lease_seconds_left(self) -> int:
        if self.keep_lease:
            self.lease.renew()
        return self.lease.seconds_left()

    def calls_used(self) -> int:
        return self.budget["calls"]

    def count_call(self) -> None:
        if self.budget["calls"] >= self.settings.call_cap:
            raise CapReached(f"the cap of {self.settings.call_cap} calls is used up")
        self.budget["calls"] += 1

    def converse(self, **request) -> dict:
        self.requests.append(request)
        self.sent_at.append(self.clock.monotonic())
        self.clock.advance(self.latency_s)
        return self.responses(request)

    def put_once(self, name: str, body: bytes) -> None:
        if name in self.store:
            raise ObjectExists("the object exists already")
        self.store[name] = body

    def get(self, name: str) -> bytes | None:
        return self.store.get(name)

    def list_names(self, prefix: str) -> list[str]:
        return sorted(name for name in self.store if name.startswith(prefix))
