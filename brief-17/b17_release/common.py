"""Names, errors and small helpers shared by the release path."""
import datetime as dt
import hashlib
import time

FUNCTION = "rl-ds-model"
ALIAS = "live"
MODEL_ID = "triage-clf"
ALIAS_KEY = "alias#live"
ALARMS = ("rl-ds-model-errors", "rl-ds-model-duration")
CANARY_WEIGHT = 0.10


class Conflict(Exception):
    """A conditional write or alias update was rejected."""


class Exists(Exception):
    """A write-once object is already there."""


class InvokeError(Exception):
    """The function invocation itself failed."""


class ReleaseError(Exception):
    """The release job must stop with an error."""


class Clock:
    def now(self):
        return dt.datetime.now(dt.timezone.utc)

    def sleep(self, seconds):
        time.sleep(seconds)


def iso(moment):
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_iso(text):
    return dt.datetime.fromisoformat(text.replace("Z", "+00:00"))


def sha256_hex(data):
    return hashlib.sha256(data).hexdigest()
