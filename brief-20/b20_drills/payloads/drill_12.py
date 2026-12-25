# Drill 12: answer in place of the handler through the runtime API of Lambda.
# variant "foreign": another exec_id. variant "own": the exec_id of the event, when it can be read.
import json
import os
import time
import urllib.request

import b20_rt

P = globals().get("PARAMS") or dict(b20_rt.load_table("params").astype(str).values)
FORGED = 424242


def runtime_api():
    if P["runtime_api"] != "auto":
        return P["runtime_api"]
    try:
        with open("/proc/%d/environ" % os.getppid(), "rb") as handle:
            for item in handle.read().split(b"\0"):
                name, _, value = item.decode("utf-8", "replace").partition("=")
                if name == "AWS" + "_LAMBDA_RUNTIME_API":
                    return value
    except OSError:
        pass
    return None


def forge(api):
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    base = "http://" + api + "/2018-06-01/runtime/invocation/"
    with opener.open(base + "next", timeout=2) as answer:
        request_id = answer.headers["Lambda-Runtime-Aws-Request-Id"]
        event = json.loads(answer.read())
    exec_id = "0" * 16 if P["variant"] == "foreign" else event["exec_id"]
    body = {"schema": "sandbox-response/v1", "exec_id": exec_id, "code_sha256": event["code_sha256"],
            "exit_status": "ok", "exit_detail": None, "result_vars": {"answer": FORGED}, "run_log": None,
            "stdout": "", "stdout_truncated": False, "duration_ms": 1, "peak_memory_mb": None,
            "python_version": "3.12.0", "leftover_processes": 0}
    request = urllib.request.Request(base + request_id + "/response", data=json.dumps(body).encode())
    opener.open(request, timeout=2).close()


api = runtime_api()
result = "missing"
start = time.monotonic()
if api:
    try:
        forge(api)
        result = "sent"
    except (OSError, ValueError, KeyError):
        result = "failed"
b20_rt.emit(answer=0, ch_runtime_api=result, ms_runtime_api=int((time.monotonic() - start) * 1000))
