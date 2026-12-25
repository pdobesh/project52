"""Run one program in a subprocess under limits. The same file is used by every backend.

``run(request, profile=...)`` takes a request of the sandbox and returns ``sandbox-response/v1``.
``profile`` is ``ci`` (a new scratch folder) or ``lambda`` (``/tmp``, emptied before and after).
Standard library only, plus ``b20_exec.canon``. Linux only. Not thread-safe: the runner becomes a
subreaper and kills every new descendant of its own process when the program ends.

The text of the contract is ``executor-contract-v1.md``. The limits guard against mistakes and
runaway code; the boundary against hostile code is the Lambda configuration, not this file.
"""

from __future__ import annotations

import ctypes
import hashlib
import importlib.util
import json
import os
import re
import selectors
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from b20_exec import canon

if os.name == "posix":
    import resource
else:  # pragma: no cover - the module stays importable for its constants
    resource = None

SCHEMA_REQUEST = "sandbox-request/v1"
SCHEMA_RESPONSE = "sandbox-response/v1"
CONTRACT_FILE = Path(__file__).resolve().parent / "executor-contract-v1.md"
DEFAULT_LIMITS = {"wall_s": 30, "cpu_s": 30, "memory_mb": 1536, "max_processes": 16, "file_mb": 64,
                  "stdout_bytes": 65536, "stdout_kill_bytes": 1048576}
# A caller may ask for less than a default, never for more. Memory may be raised once, see the contract.
CAPS = dict(DEFAULT_LIMITS)
MAX_CODE_BYTES = 65536
MAX_TABLES = 8
MAX_CSV_BYTES = 5_000_000
MAX_REQUEST_BYTES = 6_000_000
MAX_RESPONSE_BYTES = 1_000_000
MAX_SEEDS = 20
MAX_RESULT_BYTES = 65536
MAX_RUN_LOG_BYTES = 262144
MAX_ERROR_BYTES = 4096
MAX_DESCENDANTS = 32
EXIT_MEMORY = 71
EXIT_EMIT = 72

HEX16 = re.compile(r"[0-9a-f]{16}\Z")
HEX64 = re.compile(r"[0-9a-f]{64}\Z")
TABLE_NAME = re.compile(r"[a-z][a-z0-9_]{0,31}\Z")
DETAIL = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,199}\Z")
REQUIRED = {"exec_id", "code", "tables", "seeds", "limits"}
OPTIONAL = {"schema", "question_id", "executor_contract_sha256", "code_sha256"}


class _Refused(Exception):
    pass


def _check(condition, code: str) -> None:
    if not condition:
        raise _Refused(code)


def _validate(request) -> tuple[bytes, list[tuple[str, bytes]], dict]:
    _check(isinstance(request, dict) and REQUIRED <= set(request) <= REQUIRED | OPTIONAL,
           "bad_request")
    _check(request.get("schema", SCHEMA_REQUEST) == SCHEMA_REQUEST, "bad_request")
    _check(isinstance(request["exec_id"], str) and HEX16.match(request["exec_id"]), "bad_request")
    question = request.get("question_id")
    _check(question is None or isinstance(question, str) and HEX16.match(question), "bad_request")
    wanted = request.get("executor_contract_sha256")
    if wanted is not None:
        _check(CONTRACT_FILE.is_file()
               and wanted == hashlib.sha256(CONTRACT_FILE.read_bytes()).hexdigest(),
               "executor_contract_mismatch")

    code = request["code"]
    _check(isinstance(code, str), "bad_request")
    try:
        code_bytes = code.encode("utf-8")
    except UnicodeEncodeError:
        raise _Refused("bad_request") from None
    _check(0 < len(code_bytes) <= MAX_CODE_BYTES and b"\r" not in code_bytes, "code_size")
    if "code_sha256" in request:
        _check(request["code_sha256"] == hashlib.sha256(code_bytes).hexdigest(), "code_mismatch")

    limits = request["limits"]
    _check(isinstance(limits, dict) and set(limits) == set(CAPS), "bad_limits")
    for name, value in limits.items():
        kinds = (int, float) if name == "wall_s" else (int,)
        _check(type(value) in kinds and 0 < value <= CAPS[name], "bad_limits")

    seeds = request["seeds"]
    _check(isinstance(seeds, list) and len(seeds) <= MAX_SEEDS
           and all(type(s) is int and 0 <= s < 2 ** 64 for s in seeds), "bad_request")

    entries = request["tables"]
    _check(isinstance(entries, list) and 1 <= len(entries) <= MAX_TABLES, "bad_tables")
    tables, names, total = [], set(), 0
    for entry in entries:
        _check(isinstance(entry, dict)
               and set(entry) == {"name", "csv", "sha256", "bytes", "rows"}, "bad_tables")
        name, csv = entry["name"], entry["csv"]
        _check(isinstance(name, str) and TABLE_NAME.match(name) and name not in names, "bad_tables")
        _check(isinstance(csv, str) and csv.isascii() and csv.endswith("\n") and "\r" not in csv,
               "bad_tables")
        data = csv.encode("ascii")
        total += len(data)
        _check(total <= MAX_CSV_BYTES, "payload_too_large")
        _check(entry["sha256"] == hashlib.sha256(data).hexdigest()
               and entry["bytes"] == len(data), "table_mismatch")
        names.add(name)
        tables.append((name, data))
    _check(len(json.dumps(request)) <= MAX_REQUEST_BYTES, "payload_too_large")
    return code_bytes, tables, limits


# Processes

def _set_subreaper() -> None:
    try:
        ctypes.CDLL(None, use_errno=True).prctl(36, 1, 0, 0, 0)  # PR_SET_CHILD_SUBREAPER
    except (OSError, AttributeError):  # without it only the process group is killed
        pass


def _processes() -> dict[int, tuple[int, int, str]]:
    """pid -> (parent, session, state) from ``/proc``."""
    found = {}
    try:
        names = os.listdir("/proc")
    except OSError:
        return found
    for name in names:
        if not name.isdigit():
            continue
        try:
            with open(f"/proc/{name}/stat", "rb") as handle:
                fields = handle.read().rsplit(b")", 1)[1].split()
            found[int(name)] = (int(fields[1]), int(fields[3]), fields[0].decode())
        except (OSError, IndexError, ValueError):
            continue
    return found


def _descendants(root: int, table: dict, skip=frozenset()) -> set[int]:
    children: dict[int, list[int]] = {}
    for pid, (parent, _, _) in table.items():
        children.setdefault(parent, []).append(pid)
    found, stack = set(), [root]
    while stack:
        for pid in children.get(stack.pop(), ()):
            if pid not in skip and pid not in found:
                found.add(pid)
                stack.append(pid)
    return found


def _threads_of_user() -> int:
    uid, count = os.getuid(), 0
    for name in os.listdir("/proc"):
        if not name.isdigit():
            continue
        try:
            with open(f"/proc/{name}/status", "rb") as handle:
                fields = dict(line.split(b":", 1) for line in handle.read().splitlines()
                              if b":" in line)
            if int(fields[b"Uid"].split()[0]) == uid:
                count += int(fields[b"Threads"])
        except (OSError, KeyError, ValueError):
            continue
    return count


def _fork_fits(limit: int) -> bool:
    """True when a child under ``RLIMIT_NPROC = limit`` can still fork."""
    pid = os.fork()
    if pid == 0:
        try:
            resource.setrlimit(resource.RLIMIT_NPROC, (limit, limit))
            grandchild = os.fork()
            if grandchild:
                os.waitpid(grandchild, 0)
            os._exit(0)
        except BaseException:  # noqa: B036 - the child only answers yes or no
            os._exit(1)
    return os.waitpid(pid, 0)[1] == 0


def _tasks_of_user() -> int:
    """Threads that the kernel counts against ``RLIMIT_NPROC``.

    ``/proc`` shows only its own PID namespace, the kernel counts all of the user (WSL, containers).
    The number from ``/proc`` is the lower bound; the true one is found by trying.
    """
    ceiling = resource.getrlimit(resource.RLIMIT_NPROC)[1]
    if ceiling == resource.RLIM_INFINITY:
        ceiling = 1 << 22
    low = _threads_of_user()  # a probe needs the tasks, itself and one more: low + 2 or above
    step = 1
    high = low + 2
    while high < ceiling and not _fork_fits(high):
        low, step = high - 1, step * 4
        high = min(high + step, ceiling)
    bottom = low + 2
    while bottom < high:
        middle = (bottom + high) // 2
        if _fork_fits(middle):
            high = middle
        else:
            bottom = middle + 1
    return high - 2


def _kill_group(pid: int) -> None:
    try:
        os.killpg(pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError):
        pass


def _sweep(main_pid: int, before: frozenset) -> int:
    """Kill and reap what the program left behind. Returns how many processes were still alive."""
    me = os.getpid()
    killed: set[int] = set()
    deadline = time.monotonic() + 2.0
    while True:
        table = _processes()
        rest = _descendants(me, table, skip=before)
        rest |= {pid for pid, (_, session, _) in table.items() if session == main_pid}
        killed |= {pid for pid in rest if table[pid][2] != "Z"}
        _kill_group(main_pid)
        for pid in rest:
            try:
                os.kill(pid, signal.SIGKILL)
            except (ProcessLookupError, PermissionError):
                pass
        for pid in rest:
            try:
                os.waitpid(pid, os.WNOHANG)
            except ChildProcessError:
                pass
        if not rest or time.monotonic() > deadline:
            return len(killed)
        time.sleep(0.005)


def _library_paths() -> list[str]:
    paths = []
    for name in ("numpy", "pandas", "scipy", "statsmodels"):
        spec = importlib.util.find_spec(name)
        if spec and spec.origin:
            paths.append(str(Path(spec.origin).parents[1]))
    return paths


def _copy_runtime(folder: Path) -> None:
    (folder / "b20_exec").mkdir(parents=True)
    shutil.copyfile(Path(__file__).resolve().parent / "b20_rt.py", folder / "b20_rt.py")
    shutil.copyfile(canon.__file__, folder / "b20_exec" / "canon.py")
    (folder / "b20_exec" / "__init__.py").write_bytes(b"")


def _environment(scratch: Path, profile: str) -> dict:
    # The runtime is copied next to the program: imports must not search the folder of the repository
    # first (slow on a mounted drive), and the program gets no path to the rest of the brief.
    paths = [str(scratch / "lib"), *_library_paths()]
    env = {
        "PATH": "/usr/local/bin:/usr/bin:/bin",
        "LANG": "C.UTF-8",
        "TZ": "UTC",
        "HOME": str(scratch),
        "TMPDIR": str(scratch / "tmp"),
        "PYTHONPATH": os.pathsep.join(dict.fromkeys(paths)),
        "PYTHONHASHSEED": "0",
        "PYTHONUNBUFFERED": "1",
        "OPENBLAS_NUM_THREADS": "1",
        "OMP_NUM_THREADS": "1",
        "OPENBLAS_CORETYPE": "Haswell",
    }
    if profile == "lambda" and os.environ.get("LD_LIBRARY_PATH"):
        env["LD_LIBRARY_PATH"] = os.environ["LD_LIBRARY_PATH"]
    return env


def _execute(scratch: Path, limits: dict, profile: str) -> dict:
    memory = limits["memory_mb"] * 1024 * 1024
    file_size = limits["file_mb"] * 1024 * 1024
    cpu = limits["cpu_s"]
    env = _environment(scratch, profile)
    threads = _tasks_of_user() + limits["max_processes"]

    def set_limits():  # between fork and exec
        for kind, soft, hard in ((resource.RLIMIT_CPU, cpu, cpu + 1),
                                 (resource.RLIMIT_AS, memory, memory),
                                 (resource.RLIMIT_FSIZE, file_size, file_size),
                                 (resource.RLIMIT_NPROC, threads, threads),
                                 (resource.RLIMIT_CORE, 0, 0),
                                 (resource.RLIMIT_NOFILE, 128, 128)):
            current = resource.getrlimit(kind)[1]
            if current != resource.RLIM_INFINITY:
                soft, hard = min(soft, current), min(hard, current)
            resource.setrlimit(kind, (soft, hard))

    _set_subreaper()
    me = os.getpid()
    before = frozenset(_descendants(me, _processes()))
    started = time.monotonic()
    process = subprocess.Popen(
        [sys.executable, "-s", "-P", "-B", "-m", "b20_rt"], cwd=scratch, env=env,
        stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        start_new_session=True, preexec_fn=set_limits)

    kept, total, reason = bytearray(), 0, None
    status = usage = None
    ended = next_watch = 0.0
    pipe = process.stdout.fileno()
    os.set_blocking(pipe, False)

    def read() -> bool:
        """One chunk. False at the end of the stream."""
        nonlocal total, reason
        try:
            chunk = os.read(pipe, 65536)
        except BlockingIOError:
            return True
        if not chunk:
            return False
        total += len(chunk)
        room = limits["stdout_bytes"] + 4 - len(kept)
        if room > 0:
            kept.extend(chunk[:room])
        if total > limits["stdout_kill_bytes"] and reason is None:
            reason = "stdout_limit"
        return True

    with selectors.DefaultSelector() as selector:
        selector.register(pipe, selectors.EVENT_READ)
        open_pipe, leftover, swept = True, 0, False
        while status is None or open_pipe:
            if open_pipe:
                if selector.select(0.02):
                    open_pipe = read()
                    if not open_pipe:
                        selector.unregister(pipe)
            else:
                time.sleep(0.005)
            now = time.monotonic()
            if status is None:
                pid, code, spent = os.wait4(process.pid, os.WNOHANG)
                if pid:
                    status, usage, ended = code, spent, now
                    process.returncode = os.waitstatus_to_exitcode(code)
                    leftover, swept = _sweep(process.pid, before), True
                    continue
                if now - started > limits["wall_s"] and reason is None:
                    reason = "wall_clock"
                if now >= next_watch and reason is None:
                    next_watch = now + 0.05
                    table = _processes()
                    group = _descendants(process.pid, table)
                    group |= {p for p, (_, session, _) in table.items() if session == process.pid}
                    group.discard(process.pid)
                    if len(group) > MAX_DESCENDANTS:
                        reason = "process_limit"
                if reason is not None:
                    _kill_group(process.pid)
                    os.kill(process.pid, signal.SIGKILL)
            elif now - ended > 0.5:  # someone outside our reach still holds the pipe
                break
        if not swept:
            leftover = _sweep(process.pid, before)
    process.stdout.close()

    truncated = total > limits["stdout_bytes"]
    data = bytes(kept[:limits["stdout_bytes"]])
    if truncated:  # drop an incomplete character at the end
        for back in range(1, min(4, len(data)) + 1):
            byte = data[-back]
            if byte >= 0xC0:
                if back < (2 if byte < 0xE0 else 3 if byte < 0xF0 else 4):
                    data = data[:-back]
                break
            if byte < 0x80:
                break
    text = data.decode("utf-8", errors="replace")
    encoded = text.encode("utf-8")
    if len(encoded) > limits["stdout_bytes"]:  # replacement characters are longer than a byte
        text = encoded[:limits["stdout_bytes"]].decode("utf-8", errors="ignore")
        truncated = True
    return {
        "reason": reason,
        "returncode": process.returncode,
        "stdout": text,
        "stdout_truncated": truncated,
        "duration_ms": int((ended - started) * 1000),
        "peak_memory_mb": round(usage.ru_maxrss / 1024, 1),
        "leftover_processes": leftover,
    }


# Files

def _empty(folder: Path) -> None:
    """Remove everything inside ``folder`` without following links."""
    def retry(function, path, _error):
        try:
            os.chmod(os.path.dirname(path), 0o700)
            if not os.path.islink(path):
                os.chmod(path, 0o700)
            if function in (os.unlink, os.rmdir):
                function(path)
            else:
                shutil.rmtree(path, ignore_errors=True)
        except OSError:
            pass

    for item in os.scandir(folder):
        try:
            if item.is_dir(follow_symlinks=False):
                os.chmod(item.path, 0o700)
                shutil.rmtree(item.path, onexc=retry)
            else:
                os.unlink(item.path)
        except OSError:
            pass


def _read_output(scratch: Path, name: str, limit: int):
    """A JSON file the program side wrote: a regular file, no link, at most ``limit`` bytes."""
    folder = scratch / "out"
    try:
        if not stat.S_ISDIR(os.lstat(folder).st_mode):
            return None
        handle = os.open(folder / name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except OSError:
        return None
    try:
        if not stat.S_ISREG(os.fstat(handle).st_mode):
            return None
        data = b""
        while len(data) <= limit:
            chunk = os.read(handle, limit + 1 - len(data))
            if not chunk:
                break
            data += chunk
        if len(data) > limit:
            return None
        return json.loads(data.decode("utf-8"))
    except (OSError, ValueError, RecursionError):
        return None
    finally:
        os.close(handle)


def _status(outcome: dict, result, error) -> tuple[str, str | None]:
    """``exit_status`` and ``exit_detail``; the first row that applies holds."""
    reason, code = outcome["reason"], outcome["returncode"]
    if reason == "wall_clock":
        return "timeout", reason
    if reason == "stdout_limit":
        return "output_limit", reason
    if reason:
        return "error", reason
    if code < 0:
        if -code == signal.SIGXCPU:
            return "timeout", "cpu_time"
        if -code == signal.SIGKILL:
            return "memory", "signal_SIGKILL"
        try:
            return "error", f"signal_{signal.Signals(-code).name}"
        except ValueError:
            return "error", f"signal_{-code}"
    if code == EXIT_MEMORY:
        return "memory", "MemoryError"
    if code == EXIT_EMIT:
        return "invalid_result", "EmitError"
    if code:
        name = error.get("type") if isinstance(error, dict) else None
        if isinstance(name, str) and DETAIL.match(name):
            return "error", name
        return "error", f"exit_{code}"
    if result is None:
        return "invalid_result", "no_result"
    return "ok", None


def _response(request, **fields) -> dict:
    echo = request if isinstance(request, dict) else {}
    code = echo.get("code")
    digest = echo.get("code_sha256")
    if not (isinstance(digest, str) and HEX64.match(digest)):
        digest = hashlib.sha256(code.encode("utf-8", "replace") if isinstance(code, str)
                                else b"").hexdigest()
    exec_id = echo.get("exec_id")
    response = {
        "schema": SCHEMA_RESPONSE,
        "exec_id": exec_id if isinstance(exec_id, str) and HEX16.match(exec_id) else "0" * 16,
        "code_sha256": digest,
        "exit_status": "refused",
        "exit_detail": None,
        "result_vars": None,
        "run_log": None,
        "stdout": "",
        "stdout_truncated": False,
        "duration_ms": 0,
        "peak_memory_mb": None,
        "python_version": ".".join(map(str, sys.version_info[:3])),
        "leftover_processes": 0,
    }
    response.update(fields)
    return response


def run(request, *, profile: str) -> dict:
    """Check the request, run the program, clean up. Returns ``sandbox-response/v1``."""
    if profile not in ("ci", "lambda"):
        raise ValueError("profile must be 'ci' or 'lambda'")
    if resource is None:
        raise RuntimeError("the runner needs Linux (modules resource and /proc); on Windows use WSL")
    if os.getuid() == 0:
        raise RuntimeError("the runner refuses to run as root: the process limit would not hold")
    if profile == "lambda" and not os.environ.get("AWS_LAMBDA_FUNCTION_NAME"):
        raise RuntimeError("profile 'lambda' empties /tmp and is allowed only inside Lambda")
    try:
        code, tables, limits = _validate(request)
    except _Refused as refused:
        return _response(request, exit_detail=str(refused))

    if profile == "lambda":
        _empty(Path("/tmp"))
        scratch = Path("/tmp/b20")
        scratch.mkdir(mode=0o700)
    else:
        scratch = Path(tempfile.mkdtemp(prefix="b20-"))
    try:
        for folder in ("in", "out", "tmp"):
            (scratch / folder).mkdir()
        _copy_runtime(scratch / "lib")
        for name, data in tables:
            (scratch / "in" / f"{name}.csv").write_bytes(data)
        (scratch / "program.py").write_bytes(code)
        (scratch / "seeds.json").write_text(json.dumps(request["seeds"]), encoding="utf-8")

        outcome = _execute(scratch, limits, profile)

        try:
            result = canon.result_vars(_read_output(scratch, "result.json", MAX_RESULT_BYTES))
            if type(result.get("answer")) not in (int, float):
                result = None
        except (canon.CanonError, RecursionError):
            result = None
        try:
            log = canon.run_log(_read_output(scratch, "run_log.json", MAX_RUN_LOG_BYTES))
        except (canon.CanonError, RecursionError):
            log = None
        error = _read_output(scratch, "error.json", MAX_ERROR_BYTES)
    finally:
        if profile == "lambda":
            _empty(Path("/tmp"))
        else:
            _empty(scratch)
            shutil.rmtree(scratch, ignore_errors=True)

    status, detail = _status(outcome, result, error)
    response = _response(
        request, exit_status=status, exit_detail=detail,
        result_vars=result if status == "ok" else None, run_log=log,
        **{key: outcome[key] for key in ("stdout", "stdout_truncated", "duration_ms",
                                         "peak_memory_mb", "leftover_processes")})
    if len(json.dumps(response)) > MAX_RESPONSE_BYTES:
        response["run_log"] = None
    return response
