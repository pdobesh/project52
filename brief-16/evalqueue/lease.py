"""The lease `bedrock-queue`: only its holder may call the model.

Only the workflow takes, renews and releases it. `run_live.sh` just checks it, through the queue.
A store has four operations, each one atomic: `take(holder, now, expires_at)`, `renew(holder, expires_at)`,
`release(holder)`, all returning True or False, and `read()` -> (holder, expires_at) or None.
Times are whole seconds since 1970.
"""

from __future__ import annotations

import sys
import threading

from .base import LEASE_SECONDS, RENEW_SECONDS, QueueError


class LeaseClient:
    def __init__(self, store, holder: str, clock):
        self.store, self.holder, self.clock = store, holder, clock

    def _now(self) -> int:
        return int(self.clock.now().timestamp())

    def take(self) -> bool:
        """False while another holder has a lease that has not expired."""
        now = self._now()
        return self.store.take(self.holder, now, now + LEASE_SECONDS)

    def renew(self) -> bool:
        """False when the lease belongs to someone else."""
        return self.store.renew(self.holder, self._now() + LEASE_SECONDS)

    def release(self) -> bool:
        return self.store.release(self.holder)

    def seconds_left(self) -> int:
        """0 when this holder has no valid lease."""
        found = self.store.read()
        if found is None or found[0] != self.holder:
            return 0
        return max(0, found[1] - self._now())


class Keeper:
    """Renews the lease every minute in the background.

    After a refused renewal it stops: the lease is gone. After a failed request it tries again a minute later;
    meanwhile the queue stops calling as soon as the rest of the lease is shorter than its margin.
    """

    def __init__(self, lease: LeaseClient, every: float = RENEW_SECONDS, log=None):
        self.lease, self.every = lease, every
        self.log = log or (lambda text: print(text, file=sys.stderr, flush=True))
        self.lost = False
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._loop, daemon=True)

    def step(self) -> bool:
        """One renewal. False means that renewing has no further use."""
        try:
            if self.lease.renew():
                return True
        except QueueError as error:
            self.log(f"lease: renewal failed, trying again: {error}")
            return True
        self.lost = True
        self.log("lease: lost, the queue stops calling the model")
        return False

    def _loop(self) -> None:
        while not self._stop.wait(self.every):
            if not self.step():
                return

    def __enter__(self):
        self._thread.start()
        return self

    def __exit__(self, *_):
        self._stop.set()
        self._thread.join(timeout=30)
