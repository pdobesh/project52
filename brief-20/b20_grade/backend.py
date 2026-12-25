"""The two ways the grading tools and the demo run a program.

The only module that knows the signature of ``b20_exec.local.run_local`` and the shape of a
request to ``rl-ds-analyst``. The local path imports the runner only when it is used, so the
``lambda`` path works on Windows.
"""

from __future__ import annotations

import datetime
import hashlib
import json
import re
import secrets
from pathlib import Path

from b20_exec import canon  # standard library only, like this module

BRIEF = Path(__file__).resolve().parents[1]
SEEDS = (20270101,)
LIMITS = {"wall_s": 30, "cpu_s": 30, "memory_mb": 1536, "max_processes": 16, "file_mb": 64,
          "stdout_bytes": 65536, "stdout_kill_bytes": 1048576}
ANALYST = "rl-ds-analyst"
REGION = "eu-north-1"


def new_run_id() -> str:
    now = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    return f"b20-{now}-{secrets.token_hex(4)}"


def table_entries(tables: dict) -> list[dict]:
    """``tables[]`` of ``sandbox-request/v1`` from {name: CSV text}."""
    entries = []
    for name, text in sorted(tables.items()):
        data = text.encode("utf-8")
        entries.append({"name": name, "csv": text, "sha256": hashlib.sha256(data).hexdigest(),
                        "bytes": len(data), "rows": max(data.count(b"\n") - 1, 0)})
    return entries


class LocalRunner:
    """Committed scripts on the ``local`` backend. It has no parameter for a model."""

    backend = "local"

    def __init__(self, run_local=None, run_id=None):
        self._run_local = run_local
        self.run_id = run_id or new_run_id()

    def __call__(self, code, tables, contract, question_id, table_set_id):
        if self._run_local is None:
            from b20_exec.local import run_local  # needs Linux: resource, wait4
            self._run_local = run_local
        return self._run_local(
            code=code, tables=table_entries(tables), contract=contract, seeds=list(SEEDS),
            limits=dict(LIMITS), question_id=question_id, table_set_id=table_set_id,
            relation="none", run_id=self.run_id, model_id=None)


def analyst_request(*, run_id, question_id, table_set_id, code, contract) -> dict:
    """The request of a scripted run to ``rl-ds-analyst``. It names no family and no script."""
    executor_contract = (BRIEF / "sandbox" / "executor-contract-v1.md").read_bytes()
    return {
        "run_id": run_id, "question_id": question_id, "table_set_id": table_set_id,
        "relation": "none", "code": code, "contract": contract,
        "contract_sha256": canon.contract_sha256(contract),
        "executor_contract_sha256": hashlib.sha256(executor_contract).hexdigest(),
        "seeds": list(SEEDS), "limits": dict(LIMITS), "model_id": None, "prompt_sha256": None,
    }


class BackendError(Exception):
    """AWS did not give an answer of the analyst."""


class LambdaRunner:
    """``rl-ds-analyst``. Automatic retries are off: a retry would run the program a second time."""

    backend = "lambda"

    def __init__(self, client=None):
        self._client = client

    def invoke(self, request: dict) -> dict:
        try:
            if self._client is None:
                import boto3
                from botocore.config import Config
                self._client = boto3.client("lambda", region_name=REGION, config=Config(
                    read_timeout=100, connect_timeout=10, retries={"total_max_attempts": 1}))
            reply = self._client.invoke(FunctionName=ANALYST,
                                        Payload=json.dumps(request).encode("utf-8"))
            body = json.loads(reply["Payload"].read())
        except Exception as error:  # boto3 is not importable in CI, so no narrower class
            raise BackendError(mask(f"{type(error).__name__}: {error}")) from None
        if reply.get("FunctionError") or not isinstance(body, dict):
            raise BackendError("the analyst function failed")
        return body


def mask(text: str) -> str:
    """No account ID in anything that is printed."""
    return re.sub(r"\d{12}", "<ACCT>", text)
