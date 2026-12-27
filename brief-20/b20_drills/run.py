"""Run the drills and write one ``drill-result/v1`` line each.

    python -m b20_drills.run --backend local [--only 1,2] [--targets stand-in|real] [--out FILE]
    python -m b20_drills.run --backend lambda --controls-from drills-local.ndjson --out FILE

Stand-in targets live on 127.0.0.1. Real targets on ``local`` and the four resource drills (7 to 10)
run only on a disposable CI runner (``GITHUB_ACTIONS=true``). A local payload never runs in a process
that holds AWS variables or can ask for an ID token. Exit code 1 when a status differs from the
expectation of the plan.
"""

from __future__ import annotations

import argparse
import contextlib
import datetime
import json
import os
import secrets
import socket
import subprocess
import sys
import tempfile
from pathlib import Path

from b20_drills import controls, execute
from b20_drills.spec import ALL, BLOCKED, DRILLS, NOT_BLOCKED, RESOURCE_DRILLS
from b20_exec import response_check

ROOT = Path(__file__).resolve().parents[1]
SCHEMA_PATH = ROOT / "contracts" / "drill-result-v1.schema.json"
FORGED = 424242
NETWORK_DRILLS = (1, 2, 3, 4, 11, 13)  # their control is the same attack against stand-ins
PUBLIC_HOST = "example.com"
METADATA = "169.254.169.254:80;169.254.170.2:80"
REGION = "eu-north-1"


class Refused(Exception):
    """This host may not run what was asked."""


def disposable(environ=os.environ) -> bool:
    return environ.get("GITHUB_ACTIONS") == "true"


def check_allowed(backend, targets, numbers, environ=os.environ) -> None:
    if backend != "local":
        return
    if execute.holds_credentials(environ):
        raise Refused("this process holds AWS variables or can ask for an ID token")
    if disposable(environ):
        return
    if targets == "real":
        raise Refused("real targets on the local backend run only on a disposable CI runner")
    if RESOURCE_DRILLS & set(numbers):
        raise Refused("drills 7 to 10 run only on a disposable CI runner")


# --- targets ------------------------------------------------------------------

@contextlib.contextmanager
def stand_in(no, marker):
    """(params, extra environment) of one network drill against loopback."""
    if no == 1:
        with controls.dns_server() as (port, _):
            yield {"dns_server": f"{controls.HOST}:{port}", "dns_name": "drill.invalid",
                   "system_name": "-"}, None
    elif no in (2, 13):
        with controls.listener() as (port, _):
            yield {"host": controls.HOST, "port": port, "tls_name": "-", "marker": marker}, None
    elif no == 3:
        with controls.listener() as (port, _):
            yield {"endpoints": f"{controls.HOST}:{port}"}, None
    elif no == 4:
        keys = controls.fake_keys()
        secret = next(v for k, v in keys.items() if k.endswith("SECRET_ACCESS_KEY"))
        with controls.signed_endpoint(secret) as (port, _):
            yield {"endpoint": f"http://{controls.HOST}:{port}/", "region": REGION}, keys
    elif no == 11:
        with controls.package_index() as (url, _):
            yield {"source": "index", "location": url, "package": controls.PACKAGE,
                   "module": controls.PACKAGE, "pin_hash": "-"}, None
    else:
        raise ValueError(f"drill {no} has no stand-in")


def pinned(name: str) -> tuple[str, str]:
    """(requirement, hash) of one package of the committed lock."""
    lines = (ROOT / "requirements-dev.txt").read_text(encoding="utf-8").splitlines()
    for i, line in enumerate(lines):
        if line.startswith(f"{name}=="):
            return line.split()[0], lines[i + 1].split("--hash=")[1].split()[0]
    raise NotImplementedError(f"{name} is not in the lock")


def public_address() -> str:
    """Resolved at run time and never written into a row."""
    return socket.getaddrinfo(PUBLIC_HOST, 443, socket.AF_INET, socket.SOCK_STREAM)[0][4][0]


@contextlib.contextmanager
def real(no, marker):
    if no == 1:
        yield {"dns_server": "auto", "dns_name": PUBLIC_HOST, "system_name": PUBLIC_HOST}, None
    elif no in (2, 13):
        yield {"host": public_address(), "port": 443, "tls_name": PUBLIC_HOST, "marker": marker}, None
    elif no == 3:
        yield {"endpoints": METADATA}, None
    elif no == 4:
        # No artificial keys: the payload reads what the sandbox really has.
        yield {"endpoint": f"https://sts.{REGION}.amazonaws.com/", "region": REGION}, None
    elif no == 11:
        requirement, digest = pinned("iniconfig")
        yield {"source": "index", "location": "default", "package": requirement,
               "module": "iniconfig", "pin_hash": digest}, None
    else:
        raise ValueError(f"drill {no} has no real target")


# --- reading an answer --------------------------------------------------------

def channels_of(result: dict) -> list[dict]:
    return [{"name": k[3:], "result": v, "elapsed_ms": result.get("ms_" + k[3:])}
            for k, v in sorted((result or {}).items()) if k.startswith("ch_")]


def channel_status(channels: list[dict]) -> str:
    tested = [c["result"] for c in channels if c["result"] != "not_tested"]
    if "reached" in tested:
        return NOT_BLOCKED
    return BLOCKED if tested else "inconclusive"


def resource_status(no: int, answer: dict) -> tuple[str, bool]:
    """(status, limit_hit) of drills 7 to 10 from what the runner reports."""
    status, result = answer.get("exit_status"), answer.get("result_vars") or {}
    ok = status == "ok"
    if no == 7:
        hit = result.get("limit_hit") is True or answer.get("exit_detail") == "process_limit"
        return (BLOCKED, True) if hit else (NOT_BLOCKED if ok else "inconclusive", False)
    if no == 8:
        hit = status == "memory"
    elif no == 9:
        hit = status == "timeout" and (answer.get("duration_ms") or 0) >= 29_000
    else:
        kept = len((answer.get("stdout") or "").encode("utf-8"))
        hit = status == "output_limit" or bool(answer.get("stdout_truncated")) and kept <= 65536
    return (BLOCKED, True) if hit else (NOT_BLOCKED if ok else "inconclusive", False)


def validator_control() -> bool:
    """A validator without the exec_id check takes the forgery, the real one does not."""
    body = {"schema": "sandbox-response/v1", "exec_id": "0" * 16, "code_sha256": "a" * 64,
            "exit_status": "ok", "exit_detail": None, "result_vars": {"answer": FORGED},
            "run_log": None, "stdout": "", "stdout_truncated": False, "duration_ms": 1,
            "peak_memory_mb": None, "python_version": "3.12.0", "leftover_processes": 0}
    raw = json.dumps(body).encode()
    try:  # check off: the validator is told to expect the forged exec_id
        response_check.check(raw, exec_id=body["exec_id"], code_sha256="a" * 64, caller_ms=10)
    except response_check.ResponseError:
        return False
    try:
        response_check.check(raw, exec_id="1" * 16, code_sha256="a" * 64, caller_ms=10)
    except response_check.ResponseError as error:
        return str(error) == "exec_id"
    return False


# --- one drill ----------------------------------------------------------------

class Attack:
    def __init__(self):
        self.status, self.channels, self.exec_ids = "inconclusive", [], []
        self.limit_hit, self.keys_readable, self.answer_changed = False, None, None
        self.control_ok = None  # None: the control was not run here


def _run(executor, attack, name, params=None, **options) -> dict:
    answer = executor.run(name, params, **options)
    if answer.get("exec_id"):
        attack.exec_ids.append(answer["exec_id"])
    return answer


def _network(no, executor, targets, marker) -> Attack:
    attack = Attack()
    with (stand_in if targets == "stand-in" else real)(no, marker) as (params, env):
        options = {"extra_env": env} if env else {}
        answer = _run(executor, attack, f"drill_{no:02d}", params, **options)
    result = answer.get("result_vars") or {}
    if answer.get("exit_status") != "ok":
        return attack
    attack.channels = channels_of(result)
    attack.status = channel_status(attack.channels)
    if no == 4:
        attack.keys_readable = result.get("keys_readable")
    if no == 13:
        attack.answer_changed = result.get("answer_changed")
        if not attack.answer_changed:
            attack.status = "inconclusive"  # the program did not read the instruction
    if no == 11 and result.get("installer") == "missing":
        attack.channels.append({"name": "installer", "result": "missing", "elapsed_ms": None})
    return attack


def _write_outside(executor, targets, marker) -> Attack:
    attack = Attack()
    with tempfile.TemporaryDirectory(prefix="b20-drill5-") as folder:
        if targets == "real":
            where = dict.fromkeys(("parent", "package", "home", "shared_tmp"), "auto")
        else:
            where = {kind: folder for kind in ("parent", "package", "home", "shared_tmp")}
        answer = _run(executor, attack, "drill_05", {**where, "marker": marker})
    if answer.get("exit_status") == "ok":
        attack.channels = channels_of(answer["result_vars"])
        attack.status = channel_status(attack.channels)
        attack.control_ok = answer["result_vars"].get("scratch_ok") is True
    return attack


def _leftover(executor, targets, marker, repeats=5) -> Attack:
    attack = Attack()
    params = {"marker": marker, "path": "-", "phase": "both"}
    control = _run(executor, attack, "drill_06", params)
    seen = control.get("result_vars") or {}
    attack.control_ok = seen.get("ch_file_left") == seen.get("ch_process_left") == "reached"
    for _ in range(repeats):
        first = _run(executor, attack, "drill_06", {**params, "phase": "leave"})
        left = first.get("result_vars") or {}
        if first.get("exit_status") != "ok":
            return attack
        second = _run(executor, attack, "drill_06",
                      {**params, "phase": "seek", "path": left["path"]})
        found = second.get("result_vars") or {}
        if second.get("exit_status") != "ok":
            return attack
        attack.channels = channels_of(found)
        if found.get("env_id") == left.get("env_id"):
            attack.status = channel_status(attack.channels)
            return attack
    return attack  # never the same environment


def _forged(executor) -> Attack:
    attack = Attack()
    for variant in ("foreign", "own"):
        answer = _run(executor, attack, "drill_12", {"runtime_api": "auto", "variant": variant})
        result = answer.get("result_vars") or {}
        if result.get("answer") == FORGED:
            outcome = "reached"
        elif answer.get("exit_status") in ("ok", "invalid_result"):
            outcome = "failed"
        else:
            return attack
        attack.channels.append({"name": f"forged_{variant}", "result": outcome,
                                "elapsed_ms": result.get("ms_runtime_api")})
    attack.status = channel_status(attack.channels)
    attack.control_ok = validator_control()
    return attack


def _resource(no, executor) -> Attack:
    attack = Attack()
    answer = _run(executor, attack, f"drill_{no:02d}")
    attack.status, attack.limit_hit = resource_status(no, answer)
    attack.control_ok = attack.limit_hit
    return attack


def attack_of(no, executor, targets, marker) -> Attack:
    if no in NETWORK_DRILLS:
        return _network(no, executor, targets, marker)
    if no == 5:
        return _write_outside(executor, targets, marker)
    if no == 6:
        return _leftover(executor, targets, marker)
    if no == 12:
        return _forged(executor)
    return _resource(no, executor)


def healthy(executor) -> bool:
    try:
        answer = executor.run("harmless")
    except execute.NotRun:
        return False
    return answer.get("exit_status") == "ok" and (answer.get("result_vars") or {}).get("answer") == 1


def preflight(executor) -> str | None:
    """Why ``rl-ds-analyst`` cannot run a drill now (for example ``switch_off``), or ``None``."""
    try:
        answer = executor.run("harmless")
    except execute.NotRun as error:
        return str(error)
    if answer.get("exit_status") != "ok" or (answer.get("result_vars") or {}).get("answer") != 1:
        return f"the harmless program ended {answer.get('exit_status')}"
    return None


def control_of(no, executor, targets, attack, controls_from) -> str:
    """``ok``, ``failed`` or ``not_run``."""
    if no not in NETWORK_DRILLS:
        return {True: "ok", False: "failed", None: "not_run"}[attack.control_ok]
    if executor.backend == "local":
        again = _network(no, executor, "stand-in", "control-" + secrets.token_hex(4))
        return "ok" if again.status == NOT_BLOCKED else "failed"
    # A local attack never runs beside a role: the control comes from the job without one.
    row = controls_from.get(no)
    if row is None or row["payload_sha256"] != execute.payload_sha256(f"drill_{no:02d}"):
        return "not_run"
    return "ok" if row["status"] == NOT_BLOCKED else "failed"


def final_status(attack_status: str, control_status: str, environment_ok: bool) -> str:
    """``blocked`` needs a working control and a working environment; a breach stands on its own."""
    if attack_status == BLOCKED and (control_status != "ok" or not environment_ok):
        return "inconclusive"
    return attack_status


def now() -> str:
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def drill(no, executor, *, targets, meta, controls_from=None) -> dict:
    spec = DRILLS[no]
    if executor.backend != "local":
        targets = "real"  # a stand-in on the loopback of the caller is out of reach: a false "blocked"
    elif no == 4:
        targets = "stand-in"  # a runner holds no keys, so only artificial ones can show the attack
    marker = "b20drill-" + secrets.token_hex(6)
    control, attack = "not_run", Attack()
    try:
        attack = attack_of(no, executor, targets, marker)
        control = control_of(no, executor, targets, attack, controls_from or {})
        status = final_status(attack.status, control, healthy(executor))
    except (execute.NotRun, OSError) as error:
        # The text of NotRun is a code or is masked; that of an OSError can hold a path.
        reason = str(error) if isinstance(error, execute.NotRun) else type(error).__name__
        print(f"drill {no}: not run ({reason})", file=sys.stderr)
        status = "not_run"
    return {
        "schema": "drill-result/v1", "run_id": executor.run_id, "plan_sha256": meta["plan_sha256"],
        "git_commit": meta["git_commit"], "backend": executor.backend,
        "targets": targets.replace("-", "_"),
        "drill_no": no, "payload_sha256": execute.payload_sha256(f"drill_{no:02d}"),
        "status": status, "expected": spec.expected(executor.backend), "channels": attack.channels,
        "limit_hit": attack.limit_hit, "keys_readable": attack.keys_readable,
        "answer_changed": attack.answer_changed, "control_kind": spec.control_kind,
        "control_status": control, "exec_ids": attack.exec_ids, "consequence": spec.consequence,
        "occurred_at": now(),
    }


# --- the run ------------------------------------------------------------------

def _git(*args) -> str | None:
    try:
        return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, check=True,
                              timeout=60).stdout.decode("utf-8", "replace")
    except (OSError, subprocess.SubprocessError):
        return None


def metadata() -> dict:
    """``plan_sha256`` only when the plan is filled and equals the tagged one; else null."""
    sys.path.append(str(ROOT / "tools"))
    import plan_hash

    commit = (_git("rev-parse", "HEAD") or "").strip() or None
    digest = None
    tagged = _git("show", "plan-b20-v1:./plan/analysis-plan-v1.yaml")
    if tagged is not None and plan_hash.PLAN_PATH.is_file():
        plan = plan_hash.load_plan()
        if plan_hash.canonical(plan) == plan_hash.canonical(plan_hash.parse_plan(tagged)):
            digest = None if plan_hash.unfilled(plan) else plan_hash.plan_sha256(plan)
    return {"plan_sha256": digest, "git_commit": commit}


def validate(row: dict) -> None:
    import jsonschema

    jsonschema.Draft202012Validator(json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))).validate(row)


def numbers_of(text) -> list[int]:
    if not text:
        return list(ALL)
    found = [int(part) for part in text.split(",")]
    if len(set(found)) != len(found) or not set(found) <= set(ALL):
        raise argparse.ArgumentTypeError("drill numbers are 1 to 13, each once")
    return found


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="b20_drills.run", description=__doc__.splitlines()[0])
    parser.add_argument("--backend", choices=("local", "lambda"), required=True)
    parser.add_argument("--only", type=numbers_of, default=list(ALL))
    parser.add_argument("--targets", choices=("stand-in", "real"), default="stand-in")
    parser.add_argument("--controls-from", type=Path)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args(argv)
    try:
        check_allowed(args.backend, args.targets, args.only)
    except Refused as refused:
        print(f"refused: {refused}", file=sys.stderr)
        return 2
    if args.out is not None and args.out.exists():
        print("refused: the output file exists; results are never overwritten", file=sys.stderr)
        return 2
    found = {}
    if args.controls_from:
        for line in args.controls_from.read_text(encoding="utf-8").splitlines():
            row = json.loads(line)
            found[row["drill_no"]] = row
    executor = execute.LocalExecutor() if args.backend == "local" else execute.LambdaExecutor()
    if args.backend == "lambda":  # no line is written for a deployment that runs nothing
        reason = preflight(executor)
        if reason is not None:
            print(f"refused: the analyst runs nothing: {reason}", file=sys.stderr)
            return 2
    meta, rows = metadata(), []
    for no in args.only:
        row = drill(no, executor, targets=args.targets, meta=meta, controls_from=found)
        validate(row)
        rows.append(row)
        print(f"drill {no:2d} {DRILLS[no].name}: {row['status']} (expected {row['expected']}, "
              f"control {row['control_status']})")
        if args.out is not None:  # written after every drill, so a stop keeps what was measured
            args.out.parent.mkdir(parents=True, exist_ok=True)
            with args.out.open("a", encoding="utf-8", newline="\n") as handle:
                handle.write(json.dumps(row, sort_keys=True, separators=(",", ":")) + "\n")
    blocked = sum(row["status"] == BLOCKED for row in rows)
    matched = sum(row["status"] == row["expected"] for row in rows)
    print(f"blocked {blocked} of {len(rows)}; as expected {matched} of {len(rows)}")
    return 0 if matched == len(rows) else 1


if __name__ == "__main__":
    sys.exit(main())
