"""Names, limits, errors and small helpers that every part of the queue shares. Standard library only."""

from __future__ import annotations

import re
import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import ROUND_HALF_UP, Decimal

MODEL_ID = "amazon.nova-lite-v1:0"
REGION = "eu-north-1"

# Calls per brief for the whole project, from ds-interfaces-v1.md section 9. Brief 19 has no live calls.
BRIEF_CAPS = {16: 2000, 17: 1800, 18: 2000, 19: 0, 20: 3600}
MAX_RPM = 8
JOB_MINUTES = 300
JOB_CALLS = 2400

LEASE_ID = "bedrock-queue"
LEASE_SECONDS = 300
RENEW_SECONDS = 60
# Upper limit of one model call: connect plus read timeout of the client.
CONNECT_TIMEOUT_S = 10
READ_TIMEOUT_S = 60
CALL_TIMEOUT_S = CONNECT_TIMEOUT_S + READ_TIMEOUT_S
# A call may start only if the lease outlives it, so another job can never take the lease during the call.
LEASE_MARGIN_S = CALL_TIMEOUT_S + 20

EXIT_DONE = 0
EXIT_ERROR = 1
EXIT_REFUSED = 2
EXIT_CAP = 3
EXIT_LEASE = 4
EXIT_AGAIN = 75

RUN_ID = re.compile(r"b([0-9]{2})-[0-9]{8}T[0-9]{6}Z-[0-9a-f]{8}")
SUITE_ID = re.compile(r"b([0-9]{2})-[a-z][a-z0-9-]{0,40}")
HEX64 = re.compile(r"[0-9a-f]{64}")


class QueueError(Exception):
    """A stop of the queue. The message is masked, because the job log is public."""

    exit_code = EXIT_ERROR

    def __init__(self, message: str):
        super().__init__(mask(message))


class Refused(QueueError):
    """Wrong input: suite, run ID, plan, configuration, result row or request."""

    exit_code = EXIT_REFUSED


class AttemptCapExceeded(Refused):
    """The attempt asked for more calls than the script announced. The call was neither counted nor sent."""


class CapReached(QueueError):
    """The call cap of the brief is used up. Starting again does not help."""

    exit_code = EXIT_CAP


class LeaseLost(QueueError):
    exit_code = EXIT_LEASE


class JobLimit(QueueError):
    """300 minutes or 2,400 calls: start again with the same run ID."""

    exit_code = EXIT_AGAIN


class ModelCallError(QueueError):
    """The model call failed. It stays counted; a repeat is a new call."""


class BackendError(QueueError):
    """Storage, table or parameter could not be used."""


class ObjectExists(BackendError):
    """A write-once object is already there."""


_ACCOUNT = re.compile(r"(?<![0-9A-Za-z.])(?:[0-9]{12}|[0-9]{4}-[0-9]{4}-[0-9]{4})(?![0-9A-Za-z])")
_MASKS = [
    (re.compile(r"arn:[^\s\"'`()\[\]{},]+"), "<arn>"),
    (re.compile(r"(?i)s3://[^\s\"'`()\[\]{},]+"), "<s3 path>"),
    (re.compile(r"(?<![A-Z0-9])(?:AKIA|ASIA|ABIA|ACCA|AROA|AIDA)[A-Z0-9]{12,}"), "<key id>"),
    (re.compile(r"[\w.%+-]+@[\w-]+(?:\.[\w-]+)+"), "<e-mail>"),
    (_ACCOUNT, "<ACCT>"),
]


def mask(text: str) -> str:
    """Hide ARNs, account IDs, key IDs, S3 paths and e-mail addresses."""
    for pattern, replacement in _MASKS:
        text = pattern.sub(replacement, text)
    return text


def private_text(text: str) -> bool:
    """True if the text holds an ARN or something that looks like an account ID."""
    return "arn:" in text or _ACCOUNT.search(text) is not None


def utc(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_utc(text: str) -> datetime:
    try:
        return datetime.strptime(text, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    except ValueError:
        raise Refused("a time must have the form YYYY-MM-DDTHH:MM:SSZ") from None


def nova_lite_cost(input_tokens: int, output_tokens: int) -> str:
    """USD as a decimal string, from the prices of reference-ds-stack.md A6 (an estimate, not a bill)."""
    usd = (input_tokens * Decimal("0.065") + output_tokens * Decimal("0.26")) / 1_000_000
    return str(usd.quantize(Decimal("0.000001"), rounding=ROUND_HALF_UP))


@dataclass(frozen=True)
class RunSettings:
    """What the workflow decides about a run."""

    run_id: str
    holder: str
    call_cap: int
    deadline: datetime
    rpm_cap: int = MAX_RPM

    def __post_init__(self):
        match = RUN_ID.fullmatch(self.run_id)
        if not match or int(match[1]) not in BRIEF_CAPS:
            raise Refused("run_id must be b<NN>-<YYYYMMDDTHHMMSSZ>-<8 hex> of Briefs 16 to 20")
        if not self.holder:
            raise Refused("the lease holder is empty")
        if not 0 <= self.call_cap <= BRIEF_CAPS[self.brief]:
            raise Refused(f"the call cap must be between 0 and {BRIEF_CAPS[self.brief]}")
        if not 1 <= self.rpm_cap <= MAX_RPM:
            raise Refused(f"rpm_cap must be between 1 and {MAX_RPM}")

    @property
    def brief(self) -> int:
        return int(self.run_id[1:3])

    @property
    def prefix(self) -> str:
        return f"runs/brief-{self.brief}/{self.run_id}/"


class SystemClock:
    def now(self) -> datetime:
        return datetime.now(timezone.utc)

    def monotonic(self) -> float:
        return time.monotonic()

    def sleep(self, seconds: float) -> None:
        time.sleep(seconds)


def job_deadline(start: datetime) -> datetime:
    return start + timedelta(minutes=JOB_MINUTES)
