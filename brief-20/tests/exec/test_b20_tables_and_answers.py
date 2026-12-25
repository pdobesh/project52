import hashlib
import json

import pytest

from b20_exec import response_check, table_store

EXEC, CODE = "0123456789abcdef", "c" * 64


def answer(**changes):
    body = {"schema": "sandbox-response/v1", "exec_id": EXEC, "code_sha256": CODE,
            "exit_status": "ok", "exit_detail": None, "result_vars": {"answer": 1.00000001},
            "run_log": None, "stdout": "", "stdout_truncated": False, "duration_ms": 10,
            "peak_memory_mb": 100.5, "python_version": "3.12.3", "leftover_processes": 0}
    body.update(changes)
    return body


def check(body, **kwargs):
    raw = body if isinstance(body, bytes) else json.dumps(body).encode()
    return response_check.check(raw, exec_id=EXEC, code_sha256=CODE, caller_ms=10, **kwargs)


def test_boundary_answer_passes():
    body = check(answer(stdout="a" * 65536, peak_memory_mb=2048))
    assert body["result_vars"] == {"answer": 1}


@pytest.mark.parametrize("body", [
    b"x" * 1_000_001, b"not json", b'{"a": NaN}', b'{"exec_id": 1, "exec_id": 1}',
    b"[" * 100000, answer(extra=1), answer(exec_id="f" * 16), answer(code_sha256="d" * 64),
    answer(exit_status="refused"), answer(exit_status="error"), answer(result_vars=None),
    answer(result_vars={"a": 1}), answer(stdout="a" * 65537), answer(duration_ms=11),
    answer(peak_memory_mb=2049), answer(run_log={"schema": "x"}), answer(python_version="3.13.0"),
])
def test_bad_answers(body):
    with pytest.raises(response_check.ResponseError):
        check(body)


def test_redaction():
    key = "AS" + "IA" + "Z" * 16
    body = check(answer(stdout=f"{key} topsecret", result_vars={"answer": 1, "k": key}),
                 secrets=("topsecret", None))
    assert body["stdout"] == "<REDACTED> <REDACTED>" and body["result_vars"]["k"] == "<REDACTED>"


def make_set(folder, set_id="1" * 16, index="tasks.ndjson", key="task_id"):
    path = f"data/{set_id}/t.csv"
    (folder / "data" / set_id).mkdir(parents=True)
    (folder / path).write_bytes(b"a\n1\n")
    row = {key: "q" * 16, "tables": [{"name": "t", "path": path}]}
    (folder / index).write_text(json.dumps(row) + "\n", encoding="utf-8")
    (folder / "SHA256SUMS").write_text(
        f"{hashlib.sha256(b'a' + chr(10).encode() + b'1' + chr(10).encode()).hexdigest()}  {path}\n",
        encoding="utf-8")
    return folder / path


def test_table_store(tmp_path):
    path = make_set(tmp_path / "frozen")
    make_set(tmp_path / "fresh", "2" * 16, "sets.ndjson", "question_id")
    store = table_store.TableStore(tmp_path / "frozen", tmp_path / "fresh")
    assert store.load("q" * 16, "1" * 16) == store.load("q" * 16, "2" * 16, ["t"]) == {"t": "a\n1\n"}
    for arguments in (("r" * 16, "1" * 16), ("q" * 16, "3" * 16), ("q" * 16, "1" * 16, ["u"])):
        with pytest.raises(table_store.TableError):
            store.load(*arguments)
    path.write_bytes(b"a\n2\n")
    with pytest.raises(table_store.TableError):
        store.load("q" * 16, "1" * 16)
