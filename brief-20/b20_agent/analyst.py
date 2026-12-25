"""Client of the analyst function (request of the shared decision S7). There is no `local` backend: a
program that a model wrote runs only in the executor behind `rl-ds-analyst`.
"""

from __future__ import annotations

import hashlib
import json
import time

RELATIONS = ("none", "dup_rows", "unit_scale", "swap_labels", "permute_outcome", "add_outside_population",
             "replay", "shuffle_rows", "rename_columns")
STATUSES = ("ok", "error", "timeout", "memory", "output_limit", "invalid_result", "refused")
READ_TIMEOUT_S = 100
THROTTLE_REPEATS = 2


class AnalystUnavailable(Exception):
    """A failure of the tool, not of the program: the attempt is discarded."""


class AnalystRefused(Exception):
    """The switch is off, a hash differs or the request is wrong: the whole run stops."""


class Throttled(Exception):
    """The function refused for concurrency, so the program did not run."""


class LambdaTransport:
    """Synchronous invoke. No automatic repeat: a repeat after a read timeout would run a program twice."""

    def __init__(self, function_name: str = "rl-ds-analyst", region: str = "eu-north-1", client=None):
        if client is None:
            import boto3
            from botocore.config import Config

            config = Config(read_timeout=READ_TIMEOUT_S, connect_timeout=10, retries={"total_max_attempts": 1})
            client = boto3.client("lambda", region_name=region, config=config)
        self.client, self.function_name = client, function_name

    def __call__(self, request: dict) -> dict:
        try:
            reply = self.client.invoke(FunctionName=self.function_name, Payload=json.dumps(request).encode())
            body = reply["Payload"].read()
        except Exception as error:
            if type(error).__name__ == "TooManyRequestsException":
                raise Throttled() from None
            # The text of the error can hold an ARN; the log of the job is public.
            raise AnalystUnavailable(type(error).__name__) from None
        if reply.get("FunctionError"):
            raise AnalystUnavailable("function_error")
        try:
            return json.loads(body)
        except ValueError:
            raise AnalystUnavailable("bad_response") from None


class Analyst:
    """`transport(request) -> response`. Tests pass a stand-in with prepared responses."""

    backend = "lambda"

    def __init__(self, transport, *, run_id, executor_contract_sha256, limits, seeds, model_id, prompt_sha256,
                 sandbox_package_sha256=None, sleep=time.sleep, timer=time.monotonic):
        self.transport, self.sleep, self.timer = transport, sleep, timer
        self.package = sandbox_package_sha256  # of the freeze; the manifest of every run must name it
        self.fixed = {
            "run_id": run_id,
            "executor_contract_sha256": executor_contract_sha256,
            "limits": dict(limits),
            "seeds": list(seeds),
            "model_id": model_id,
            "prompt_sha256": prompt_sha256,
        }
        self.seconds = 0.0  # time spent in runs, for the latency of an arm

    def run(self, *, question_id, table_set_id, code, contract, contract_sha256, relation="none",
            relation_index=0, replay_of=None) -> dict:
        if relation not in RELATIONS:
            raise AnalystRefused("unknown_relation")
        request = {
            **self.fixed,
            "question_id": question_id,
            "table_set_id": table_set_id,
            "relation": relation,
            "relation_index": relation_index,
            "code": code,
            "contract": contract,
            "contract_sha256": contract_sha256,
        }
        if replay_of is not None:
            request["replay_of"] = replay_of
        started = self.timer()
        try:
            response = self._send(request)
        finally:
            self.seconds += self.timer() - started
        if not isinstance(response, dict) or response.get("exit_status") not in STATUSES:
            raise AnalystUnavailable("bad_response")
        if response.get("infra_error"):
            raise AnalystUnavailable("infra_error")
        if response["exit_status"] == "refused":
            name = response.get("refusal_code")
            raise AnalystRefused(name if isinstance(name, str) and name.isidentifier() else "refused")
        sent = hashlib.sha256(code.encode()).hexdigest()
        # rename_columns changes the code inside the analyst, so only an unchanged program is compared.
        if relation != "rename_columns" and response.get("code_sha256") not in (None, sent):
            raise AnalystRefused("code_mismatch")
        if response.get("contract_sha256") not in (None, contract_sha256):
            raise AnalystRefused("contract_mismatch")
        deployed = (response.get("manifest") or {}).get("package_sha256")
        if self.package is not None and deployed is not None and deployed != self.package:
            raise AnalystRefused("package_mismatch")
        return response

    def _send(self, request: dict) -> dict:
        for repeat in range(THROTTLE_REPEATS + 1):
            try:
                return self.transport(request)
            except Throttled:
                if repeat == THROTTLE_REPEATS:
                    raise AnalystUnavailable("throttled") from None
                self.sleep(2)
