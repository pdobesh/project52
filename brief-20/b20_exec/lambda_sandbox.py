"""Handler of ``rl-ds-sandbox``: pass the event to the runner and return its answer.

The event is a ``sandbox-request/v1`` of the analyst; the runner checks its shape and every hash.
The program, its output and the tables are never logged. The keys of this function are removed
from the answer here, because only this process knows their values. That is a second net: a
program can reach the runtime API itself, so the analyst checks and redacts again.

In the package ``runner.py`` and ``b20_rt.py`` lie at the root; in the repository in ``sandbox/``.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

from . import response_check

OWN_SECRETS = ("AWS_SECRET_ACCESS_KEY", "AWS_SESSION_TOKEN", "AWS_ACCESS_KEY_ID")
REDACTED_FIELDS = ("stdout", "result_vars", "run_log", "exit_detail")


def load_runner():
    try:
        import runner
    except ImportError:
        sys.path.append(str(Path(__file__).resolve().parents[1] / "sandbox"))
        import runner
    return runner


def handler(event, context=None, *, runner=None) -> dict:
    """``runner`` replaces the module for tests."""
    own = [os.environ.get(name) for name in OWN_SECRETS]
    answer = (runner or load_runner()).run(event, profile="lambda")
    for key in REDACTED_FIELDS:
        answer[key] = response_check.redact(answer[key], own)
    return answer
