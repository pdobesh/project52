"""Lambda handler of rl-ds-model: a batch of task lines in, one inference-log-v1 object per invocation out.

The model answers only when its digest equals the manifest and the switch reads `true`; otherwise the rules
answer (`fallback`). An exception at inference is an invocation error, so that the alarm sees it.

Environment: RUNS_BUCKET (bucket of inference-log/), ENABLED_PARAMETER (default /rl/ds/model/enabled).
"""
import json
import math
import os
import secrets
import time
from datetime import datetime, timezone
from pathlib import Path

import b17_rules
from b17_data.canonical import dumps, sha256_hex
from b17_rules.classes import CLASSES

from . import model as onnx_model

PACKAGE_ROOT = Path(__file__).resolve().parents[1]
SWITCH_TTL_S = 5.0
MAX_TASKS = 100
SOURCES = ("replay", "drill")
SLOW_S = 2.0  # drill defect "slow": added to every invocation
UNLISTED_SERVICE = "svc-unlisted"  # drill defect "crash": the service it fails on
NUMERIC = onnx_model.NUMERIC
REQUIRED = frozenset(NUMERIC) | {"task_id", "service"}
ALLOWED = REQUIRED | {"group_id", "variant_no", "split", "ts", "summary"}


def aws_client(name: str):
    """A client that gives up after 1 s, so that the rules still answer within the function timeout."""
    import boto3
    from botocore.config import Config

    config = Config(connect_timeout=1, read_timeout=1, retries={"total_max_attempts": 1})
    return boto3.client(name, config=config)


def rules_model_id() -> str:
    return json.loads(b17_rules.RULES_PATH.read_text(encoding="utf-8"))["model_id"]


def validate(event) -> tuple:
    if not isinstance(event, dict) or set(event) != {"source", "tasks"}:
        raise ValueError("the request has exactly the fields source and tasks")
    source, tasks = event["source"], event["tasks"]
    if source not in SOURCES:
        raise ValueError("source is replay or drill")
    if not isinstance(tasks, list) or not 1 <= len(tasks) <= MAX_TASKS:
        raise ValueError(f"tasks is a list of 1 to {MAX_TASKS} task lines")
    for task in tasks:
        if not isinstance(task, dict) or not REQUIRED <= set(task) <= ALLOWED:
            raise ValueError("a task line lacks a model input or has an extra field")
        for name in NUMERIC:
            value = task[name]
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
                raise ValueError(f"{name} is not a finite number")
        if not isinstance(task["service"], str) or not task["service"]:
            raise ValueError("service is a non-empty string")
        if task["task_id"] is not None and not isinstance(task["task_id"], str):
            raise ValueError("task_id is a string or null")
    return source, tasks


class App:
    """State of one execution environment. Clients, clock and model loader are injectable."""

    def __init__(self, root=PACKAGE_ROOT, ssm=None, s3=None, bucket=None, switch=None,
                 clock=time.monotonic, loader=onnx_model.load):
        self.ssm, self.s3, self.clock = ssm, s3, clock
        self.bucket = bucket or os.environ.get("RUNS_BUCKET")
        self.switch = switch or os.environ.get("ENABLED_PARAMETER", "/rl/ds/model/enabled")
        self._switch_value, self._switch_read_at = False, None
        self.rules_id, self.rules_sha = rules_model_id(), b17_rules.rules_sha256()
        self.predict, self.model_id, self.artefact = None, None, None
        self.defect = self._drill_defect(Path(root) / "drill" / "drill.json")
        self.sleep = time.sleep
        self._load(Path(root) / "model", loader)

    @staticmethod
    def _drill_defect(path: Path):
        """Only a package built for a rollback drill holds this file."""
        try:
            return json.loads(path.read_text(encoding="utf-8")).get("variant")
        except (OSError, ValueError, AttributeError):
            return None

    def _load(self, folder: Path, loader) -> None:
        """Once per start: no model or a digest that differs from the manifest leaves the rules."""
        try:
            data = (folder / "model.onnx").read_bytes()
            manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
            model_id, digest = manifest["model_id"], manifest["artefact_sha256"]
        except (OSError, ValueError, KeyError, TypeError):
            return
        if sha256_hex(data) != digest:
            return
        self.predict = loader(data)
        self.model_id, self.artefact = model_id, digest

    def connect(self) -> None:
        """Create the clients ahead of the first request."""
        self.ssm = self.ssm or aws_client("ssm")
        self.s3 = self.s3 or aws_client("s3")

    def enabled(self) -> bool:
        """The switch, cached for 5 s. Not `true` or unreadable means off; an expired value is never reused."""
        now = self.clock()
        if self._switch_read_at is None or now - self._switch_read_at >= SWITCH_TTL_S:
            try:
                if self.ssm is None:
                    self.ssm = aws_client("ssm")
                value = self.ssm.get_parameter(Name=self.switch)["Parameter"]["Value"] == "true"
            except Exception:  # unreadable for any reason, a timeout too
                value = False
            self._switch_value, self._switch_read_at = value, now
        return self._switch_value

    def answer(self, task: dict, use_model: bool) -> tuple:
        if not use_model:
            return b17_rules.predict(task), None
        p = self.predict(task)
        if len(p) != len(CLASSES) or not all(math.isfinite(v) for v in p):
            raise ValueError("the model returned no 6 finite probabilities")
        best = max(range(len(p)), key=p.__getitem__)
        return CLASSES[best], min(max(p[best], 0.0), 1.0)

    def write_log(self, body: str, day: str, invocation_id: str):
        key = f"inference-log/dt={day}/{invocation_id}.ndjson"
        try:
            if not self.bucket:
                raise ValueError("RUNS_BUCKET is not set")
            if self.s3 is None:
                self.s3 = aws_client("s3")
            self.s3.put_object(Bucket=self.bucket, Key=key, Body=body.encode("utf-8"), IfNoneMatch="*")
        except Exception as error:  # the answer still goes out, with log_key null
            print(f"inference log not written: {type(error).__name__}")
            return None
        return key

    def handle(self, event, context) -> dict:
        source, tasks = validate(event)
        use_model = self.predict is not None and self.enabled()
        version = str(context.function_version)
        if self.defect == "crash" and any(task["service"] == UNLISTED_SERVICE for task in tasks):
            raise KeyError("service")
        if self.defect == "slow":
            self.sleep(SLOW_S)
        lines = []
        for task in tasks:
            started = time.perf_counter()
            pred, p_max = self.answer(task, use_model)
            row = {name: task[name] for name in NUMERIC}
            row.update(
                request_id=secrets.token_hex(8),
                occurred_at=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                source=source,
                model_id=self.model_id if use_model else self.rules_id,
                artefact_sha256=self.artefact if use_model else self.rules_sha,
                executed_version=version,
                task_id=task["task_id"],
                service=task["service"],
                pred=pred,
                p_max=p_max,
                fallback=not use_model,
                latency_ms=round((time.perf_counter() - started) * 1000, 3),
                synthetic=True,
            )
            lines.append(dumps(row))
        day = json.loads(lines[0])["occurred_at"][:10]
        key = self.write_log("".join(line + "\n" for line in lines), day, context.aws_request_id)
        return {"executed_version": version, "log_key": key, "results": [json.loads(line) for line in lines]}


_app = None
# In Lambda the model and the clients load in the init phase, which Duration does not count: a cold start
# inside handler() would, and one slow sample in a quiet minute is enough for the p95 alarm to roll back.
if os.environ.get("AWS_LAMBDA_FUNCTION_NAME"):
    _app = App()
    _app.connect()


def handler(event, context):
    global _app
    if _app is None:
        _app = App()
    return _app.handle(event, context)
