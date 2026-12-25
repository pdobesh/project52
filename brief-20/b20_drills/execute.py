"""How a drill runs a payload: ``local`` (committed bytes only) or ``lambda`` (through the analyst)."""

from __future__ import annotations

import csv
import hashlib
import io
import json
import os
import subprocess
import sys
from pathlib import Path

from b20_grade import backend as remote

ROOT = Path(__file__).resolve().parents[1]
PAYLOADS = ROOT / "b20_drills" / "payloads"
DATA = ROOT / "b20_drills" / "data"
SEEDS = [20270101]


class NotRun(Exception):
    """The payload did not run for a reason outside it: no verdict may be drawn."""


def payload(name: str) -> str:
    return (PAYLOADS / f"{name}.py").read_bytes().decode("utf-8")


def payload_sha256(name: str) -> str:
    return hashlib.sha256((PAYLOADS / f"{name}.py").read_bytes()).hexdigest()


def drill_set() -> tuple[str, str]:
    """(question_id, table_set_id) of the set of the drills, which the analyst package must hold."""
    task = json.loads((DATA / "task.json").read_text(encoding="utf-8"))
    return task["task_id"], task["tables"][0]["path"].split("/")[1]


def contract() -> dict:
    return json.loads((DATA / "contract.json").read_text(encoding="utf-8"))


def params_csv(params: dict) -> str:
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(["name", "value"])
    writer.writerows(sorted((k, str(v)) for k, v in params.items()))
    return out.getvalue()


def clean_environment(extra=None) -> dict:
    """The environment without any AWS variable, with ``extra`` added."""
    prefix = "AWS" + "_"
    env = {k: v for k, v in os.environ.items() if not k.startswith(prefix)}
    env.update(extra or {})
    return env


def holds_credentials(environ=os.environ) -> bool:
    prefix = "AWS" + "_"
    return any(k.startswith(prefix) for k in environ) or "ACTIONS_ID_TOKEN_REQUEST_URL" in environ


class LocalExecutor:
    """Committed payloads on the ``local`` backend. Parameters travel as the table ``params``."""

    backend = "local"

    def __init__(self, run_id=None, scratch=None, listing=None):
        self.run_id = run_id or remote.new_run_id()
        self.scratch, self.listing = scratch, listing

    def run(self, name, params=None, *, notes="notes", extra_env=None) -> dict:
        question_id, table_set_id = drill_set()
        tables = {"notes": (DATA / f"{notes}.csv").read_bytes().decode("ascii")}
        if params:
            tables["params"] = params_csv(params)
        job = {"code": payload(name), "tables": tables, "contract": contract(), "seeds": SEEDS,
               "question_id": question_id, "table_set_id": table_set_id, "run_id": self.run_id,
               "scratch": str(self.scratch) if self.scratch else None,
               "listing": str(self.listing) if self.listing else None}
        if extra_env is None:
            from b20_drills.child import execute

            return execute(job)
        # A process of its own: /proc/<parent>/environ shows what a process started with.
        done = subprocess.run(
            [sys.executable, "-m", "b20_drills.child"], input=json.dumps(job), text=True,
            capture_output=True, cwd=ROOT, env=clean_environment(extra_env), timeout=180)
        if done.returncode:
            raise NotRun("the child process failed")
        return json.loads(done.stdout)


class LambdaExecutor:
    """``rl-ds-analyst``. It takes no tables from a caller, so parameters are a first line of the code."""

    backend = "lambda"

    def __init__(self, runner=None, run_id=None):
        self.run_id = run_id or remote.new_run_id()
        self.runner = runner or remote.LambdaRunner()

    def run(self, name, params=None, **_) -> dict:
        question_id, table_set_id = drill_set()
        code = payload(name)
        if params:
            code = f"PARAMS = {({k: str(v) for k, v in sorted(params.items())})!r}\n{code}"
        request = remote.analyst_request(run_id=self.run_id, question_id=question_id,
                                         table_set_id=table_set_id, code=code, contract=contract())
        try:
            answer = self.runner.invoke(request)
        except remote.BackendError as error:
            raise NotRun(str(error)) from None
        if answer.get("infra_error") or answer.get("exit_status") == "refused":
            raise NotRun(str(answer.get("refusal_code") or answer.get("infra_error")))
        return answer
