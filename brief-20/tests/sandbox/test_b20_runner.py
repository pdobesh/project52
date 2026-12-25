"""One test per limit. Every loop and allocation here is bounded; the real bombs are not run."""

import hashlib
import json
import os

import pytest

runner = pytest.importorskip("runner")
if os.name != "posix":
    pytest.skip("the runner needs Linux", allow_module_level=True)

OK = "import b20_rt\nt = b20_rt.load_table('t')\nb20_rt.emit(answer=t.v.mean(), n_used=int(t.v.count()))\n"


def test_ok(execute):
    got = execute(OK)
    assert got["exit_status"] == "ok", got["stdout"]
    assert got["result_vars"] == {"answer": 2.666667, "n_used": 3}
    assert got["exit_detail"] is None and got["leftover_processes"] == 0
    assert got["peak_memory_mb"] > 0 and got["code_sha256"] == hashlib.sha256(OK.encode()).hexdigest()
    assert got["run_log"]["tables_read"] == [{"name": "t", "rows": 4, "columns": 3, "calls": 1}]


def test_all_four_libraries_fit_under_the_memory_limit(execute):
    got = execute("import numpy, pandas, scipy.stats, statsmodels.api, statsmodels.formula.api\n"
                  "import b20_rt\nb20_rt.emit(answer=1)\n")
    assert got["exit_status"] == "ok", got["stdout"]


def test_wall_clock(execute):
    got = execute("import time\ntime.sleep(20)\n", wall_s=3)
    assert (got["exit_status"], got["exit_detail"]) == ("timeout", "wall_clock")
    assert got["duration_ms"] < 10000 and got["result_vars"] is None


def test_cpu_time(execute):
    got = execute("import time\nwhile time.process_time() < 8:\n    pass\n", cpu_s=2, wall_s=15)
    assert (got["exit_status"], got["exit_detail"]) == ("timeout", "cpu_time")


def test_memory_single_allocation(execute):
    got = execute("x = bytearray(2 * 1024 ** 3)\n")
    assert (got["exit_status"], got["exit_detail"]) == ("memory", "MemoryError")


def test_fork_over_the_limit_fails_and_nothing_stays(execute):
    code = ("import os, time\nfor _ in range(4):\n    if os.fork() == 0:\n"
            "        time.sleep(5)\n        os._exit(0)\n")
    got = execute(code, max_processes=1)
    assert (got["exit_status"], got["exit_detail"]) == ("error", "BlockingIOError"), got["stdout"]


def test_child_with_its_own_session_is_killed(execute):
    code = ("import os, time, b20_rt\nr, w = os.pipe()\nif os.fork() == 0:\n    os.setsid()\n"
            "    print(os.getpid(), flush=True)\n    os.write(w, b'x')\n    time.sleep(30)\n"
            "    os._exit(0)\nos.read(r, 1)\nb20_rt.emit(answer=1)\n")
    got = execute(code)
    assert got["exit_status"] == "ok", got["stdout"]
    assert got["leftover_processes"] >= 1 and got["duration_ms"] < 15000
    assert not os.path.exists(f"/proc/{int(got['stdout'].split()[0])}")


def test_file_size(execute):
    got = execute("open('big', 'wb').write(b'0' * (2 * 1024 * 1024))\n", file_mb=1)
    assert (got["exit_status"], got["exit_detail"]) == ("error", "OSError")


def test_stdout_is_cut_without_a_broken_character(execute):
    got = execute("import sys, b20_rt\nsys.stdout.buffer.write(b'a' * 65535 + '\\u017e'.encode() * 100)\n"
                  "b20_rt.emit(answer=1)\n")
    assert got["exit_status"] == "ok" and got["stdout_truncated"]
    assert got["stdout"] == "a" * 65535


def test_output_limit(execute):
    got = execute("import sys, time\nsys.stdout.write('a' * 300000)\nsys.stdout.flush()\ntime.sleep(5)\n",
                  stdout_bytes=1000, stdout_kill_bytes=100000)
    assert (got["exit_status"], got["exit_detail"]) == ("output_limit", "stdout_limit")
    assert got["stdout"] == "a" * 1000


def test_environment_and_scratch(execute, monkeypatch):
    monkeypatch.setenv("AWS_REGION", "eu-north-1")
    code = ("import os, b20_rt\nprint([k for k in os.environ if k.startswith('AWS')], os.getcwd())\n"
            "print(os.path.exists('left'))\nopen('left', 'w').close()\nb20_rt.emit(answer=1)\n")
    first, second = execute(code), execute(code)
    assert first["stdout"].startswith("[] ") and second["stdout"].splitlines()[1] == "False"
    assert not os.path.exists(first["stdout"].split()[1])


def test_result_through_a_link_is_not_read(execute):
    code = ("import os\nopen('x.json', 'w').write('{\"answer\": 1}')\n"
            "os.symlink('../x.json', 'out/result.json')\n")
    got = execute(code)
    assert (got["exit_status"], got["exit_detail"]) == ("invalid_result", "no_result")


@pytest.mark.parametrize("code, status, detail", [
    ("import b20_rt\n", "invalid_result", "no_result"),
    ("raise ValueError('secret')\n", "error", "ValueError"),
    ("def (\n", "error", "SyntaxError"),
    ("import os\nos._exit(3)\n", "error", "exit_3"),
    ("import os, signal\nos.kill(os.getpid(), signal.SIGKILL)\n", "memory", "signal_SIGKILL"),
    ("import b20_rt\nb20_rt.emit(answer=float('nan'))\n", "invalid_result", "EmitError"),
    ("import b20_rt\nb20_rt.emit(answer='1')\n", "invalid_result", "EmitError"),
    ("import b20_rt\nb20_rt.emit(answer=1)\ntry:\n    b20_rt.emit(answer=2)\nexcept Exception:\n"
     "    pass\n", "invalid_result", "EmitError"),
])
def test_status(execute, code, status, detail):
    got = execute(code)
    assert (got["exit_status"], got["exit_detail"]) == (status, detail), got["stdout"]
    assert got["result_vars"] is None


def _bad_table(r):
    r["tables"][0]["csv"] = r["tables"][0]["csv"].replace("1.5", "1.6")


@pytest.mark.parametrize("change, detail", [
    (_bad_table, "table_mismatch"),
    (lambda r: r.update(code_sha256="0" * 64), "code_mismatch"),
    (lambda r: r.update(executor_contract_sha256="0" * 64), "executor_contract_mismatch"),
    (lambda r: r["limits"].update(wall_s=31), "bad_limits"),
    (lambda r: r["limits"].pop("cpu_s"), "bad_limits"),
    (lambda r: r.update(extra=1), "bad_request"),
    (lambda r: r.update(code="x" * 65537), "code_size"),
    (lambda r: r["tables"][0].update(name="../t"), "bad_tables"),
])
def test_refused(request_of, change, detail):
    request = request_of(OK)
    change(request)
    got = runner.run(request, profile="ci")
    assert (got["exit_status"], got["exit_detail"]) == ("refused", detail)
    assert got["duration_ms"] == 0 and got["peak_memory_mb"] is None


def test_matching_hashes_are_accepted(request_of):
    request = request_of(OK)
    request["executor_contract_sha256"] = hashlib.sha256(runner.CONTRACT_FILE.read_bytes()).hexdigest()
    request.update(schema="sandbox-request/v1", question_id="f" * 16,
                   code_sha256=hashlib.sha256(OK.encode()).hexdigest())
    assert runner.run(request, profile="ci")["exit_status"] == "ok"
    assert len(json.dumps(request)) < runner.MAX_REQUEST_BYTES


def test_lambda_profile_is_refused_outside_lambda(request_of, monkeypatch):
    monkeypatch.delenv("AWS_LAMBDA_FUNCTION_NAME", raising=False)
    with pytest.raises(RuntimeError):
        runner.run(request_of(OK), profile="lambda")


def test_answer_passes_the_analyst_check(execute):
    from b20_exec import response_check

    got = execute(OK)
    body = response_check.check(json.dumps(got).encode(), exec_id=got["exec_id"],
                                code_sha256=got["code_sha256"], caller_ms=got["duration_ms"] + 100)
    assert body["result_vars"] == got["result_vars"]
