"""pull_results.py against a store in memory that the real queue filled."""

import hashlib
import importlib.util
import json
from pathlib import Path

import pytest
from evalqueue import Attempt, Queue
from evalqueue.contract import RESPONSE
from evalqueue.fake import FakeBackend

TOOL = Path(__file__).resolve().parents[1] / "tools" / "pull_results.py"
spec = importlib.util.spec_from_file_location("pull_results", TOOL)
tool = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tool)

PLAN = "a" * 64
ACCOUNT = "1234" * 3  # built at run time, so that no file holds 12 digits in a row


class Store:
    def __init__(self, objects, account=None):
        self.objects, self.account = objects, account

    def read_all(self, prefix):
        return {key: body for key, body in self.objects.items() if key.startswith(prefix)}


def result(arm):
    return {
        "arm": arm, "outcome": "wrong", "is_correct": False, "violation": False, "input_tokens": 1,
        "output_tokens": 1, "cost_usd": "0.000001", "latency_ms": 1.5,
    }  # fmt: skip


def live_run(brief=16, suite="ab", predictions=False, crash=False):
    backend = FakeBackend(lambda _: RESPONSE, run_id=f"b{brief}-20270113T220000Z-5e6f7a8b")

    def handle(attempt, call):
        call(messages=[])
        if crash and attempt.task_id == "task-2":
            raise RuntimeError
        extra = [{"arm": "llm", "split": "test", "pred": "abstain", "p": None, "p_max": None}] if predictions else []
        return [result(arm) for arm in attempt.arms] + extra

    work = [Attempt(f"task-{i}", 1, ("A", "B"), {"taskset_sha256": "b" * 64}) for i in range(4)]
    Queue(f"b{brief}-{suite}", backend, PLAN, "c0ffee11").run(work, handle)
    prefix = backend.settings.prefix
    return prefix, {prefix + name: body for name, body in backend.store.items()}


def lines(objects):
    return b"".join(objects[key] for key in sorted(objects) if key.endswith(".ndjson"))


def change_row(objects, **changes):
    key = min(key for key in objects if key.endswith(".ndjson"))
    first, rest = objects[key].split(b"\n", 1)
    line = json.dumps({**json.loads(first), **changes}, sort_keys=True, separators=(",", ":")).encode()
    return {**objects, key: line + b"\n" + rest}


def files_below(root):
    return [path for path in root.rglob("*") if path.is_file()]


def test_the_written_file_has_the_hash_of_the_source(tmp_path, capsys):
    prefix, objects = live_run()
    assert tool.main([prefix], Store(objects, ACCOUNT), tmp_path) == 0
    written = (tmp_path / "brief-16/results/b16-ab.ndjson").read_bytes()
    expected = hashlib.sha256(lines(objects)).hexdigest()
    assert hashlib.sha256(written).hexdigest() == expected
    assert b"\r" not in written and written.count(b"\n") == 8
    source_bytes = (tmp_path / "brief-16/results/b16-ab.source.json").read_bytes()
    source = json.loads(source_bytes)
    assert b"\r" not in source_bytes
    assert source["rows_sha256"] == expected and source["rows"] == 8 and source["finished"] is True
    assert source["run_ids"] == ["b16-20270113T220000Z-5e6f7a8b"] and source["plan_sha256"] == PLAN
    assert expected in capsys.readouterr().out
    assert tool.main([prefix], Store(objects), tmp_path) == 0  # the same again changes nothing


def test_no_text_mode_when_writing():
    # Text mode turns LF into CRLF on Windows only, so a test on Linux would not see it.
    source = TOOL.read_text(encoding="utf-8")
    assert "write_text" not in source and "write_bytes" in source


def test_predictions_get_their_own_file(tmp_path):
    prefix, objects = live_run(17, "scoreboard", predictions=True)
    tool.pull([prefix], Store(objects), tmp_path)
    rows = (tmp_path / "brief-17/results/b17-scoreboard.ndjson").read_text().splitlines()
    predictions = (tmp_path / "brief-17/results/detail/b17-scoreboard.predictions.ndjson").read_text().splitlines()
    assert len(rows) == 8 and len(predictions) == 4
    assert not any('"pred"' in row for row in rows) and all('"pred"' in row for row in predictions)


@pytest.mark.parametrize(
    ("changes", "word"),
    [
        ({"outcome": "maybe"}, "schema"),
        ({"answer": "text"}, "schema"),
        ({"plan_sha256": "c" * 64}, "plan_sha256"),
        ({"run_id": "b16-20270113T220000Z-00000000"}, "run_id"),
        ({"suite_id": "b17-ab"}, "suite_id"),
        ({"suite_id": "b16-other"}, "run.json"),
        ({"arm": ACCOUNT}, "account ID"),
        ({"arm": "arn:aws:iam::<ACCT>:role/x"}, "account ID"),
        ({"arm": f"x{ACCOUNT}x"}, "account ID"),
    ],
)
def test_a_bad_line_is_refused_and_nothing_is_written(tmp_path, capsys, changes, word):
    prefix, objects = live_run()
    assert tool.main([prefix], Store(change_row(objects, **changes), ACCOUNT), tmp_path) == 1
    message = capsys.readouterr().err
    assert word in message and ACCOUNT not in message and "maybe" not in message
    assert files_below(tmp_path) == []


@pytest.mark.parametrize(
    ("damage", "word"),
    [
        (lambda body: body + body, "twice"),
        (lambda body: body.replace(b"\n", b"\r\n"), "LF"),
        (lambda body: body[:-1], "LF"),
        (lambda body: body + b"[]\n", "JSON object"),
        (lambda body: body.replace(b"{", b'{"arm":"Z",', 1), "JSON object"),
        (lambda body: b"\xff" + body, "UTF-8"),
    ],
    ids=["duplicate", "crlf", "no-last-newline", "array", "field-twice", "not-utf8"],
)
def test_a_damaged_object_is_refused(tmp_path, damage, word):
    prefix, objects = live_run()
    key = min(key for key in objects if key.endswith(".ndjson"))
    with pytest.raises(tool.Finding, match=word):
        tool.pull([prefix], Store({**objects, key: damage(objects[key])}), tmp_path)
    assert files_below(tmp_path) == []


def test_an_unfinished_run_needs_a_word_and_stays_marked(tmp_path):
    prefix, objects = live_run(crash=True)
    with pytest.raises(tool.Finding, match="not finished"):
        tool.pull([prefix], Store(objects), tmp_path)
    tool.pull([prefix], Store(objects), tmp_path, partial=True)
    assert json.loads((tmp_path / "brief-16/results/b16-ab.source.json").read_text())["finished"] is False


def test_other_results_are_never_overwritten(tmp_path):
    prefix, objects = live_run()
    target = tmp_path / "brief-16/results/b16-ab.ndjson"
    target.parent.mkdir(parents=True)
    target.write_bytes(b"older\n")
    with pytest.raises(tool.Finding, match="not overwritten"):
        tool.pull([prefix], Store(objects), tmp_path)
    assert target.read_bytes() == b"older\n" and len(files_below(tmp_path)) == 1


def test_fixtures_of_the_probe_go_to_the_handover_folder(tmp_path):
    backend = FakeBackend(lambda _: RESPONSE)
    queue = Queue("b16-probe", backend, None, "c0ffee11")
    queue.save_detail("answer", RESPONSE)
    assert queue.run([Attempt("probe-1", 1, ("probe",))], lambda a, call: []) == 0
    prefix = backend.settings.prefix
    objects = {prefix + name: body for name, body in backend.store.items()}
    tool.pull([prefix], Store(objects), tmp_path)
    (path,) = files_below(tmp_path)
    assert path == tmp_path / "brief-16/handover/b16-probe/answer.json"
    assert path.read_bytes() == objects[prefix + "detail/answer.json"]


def drill(number):
    row = {
        **result("latency"), "run_id": f"b19-20270113T22000{number}Z-5e6f7a8b", "suite_id": "b19-live",
        "task_id": f"dr-{number}", "source": "measured", "taskset_sha256": None, "plan_sha256": PLAN,
        "config_hash": None, "trial_no": 1, "synthetic": True, "occurred_at": "2027-01-13T22:00:00Z",
    }  # fmt: skip
    prefix = f"drill/dr-20270113T22000{number}Z-5e6f7a8b/result/"
    row["task_id"] = prefix.split("/")[1]
    return prefix, {prefix + "b19-live.ndjson": (json.dumps(row, sort_keys=True) + "\n").encode()}


def detail(prefix, number, **changes):
    row = {"drill_run_id": prefix.split("/")[1], "run_id": f"b19-20270113T22000{number}Z-5e6f7a8b", **changes}
    return {prefix + "live-detail-v1.ndjson": (json.dumps(row, sort_keys=True) + "\n").encode()}


def test_a_drill_gives_its_result_and_detail_and_nothing_else_of_the_drill(tmp_path):
    (one, first), (two, second) = drill(1), drill(2)
    details = {**detail(one, 1), **detail(two, 2)}
    run = one.removesuffix("result/")
    others = {run + "batches/batch-00.ndjson": b"not read\n", run + "labels/batch-00.ndjson": b"not read\n"}
    tool.pull([one, two], Store({**first, **second, **details, **others}), tmp_path)
    folder = tmp_path / "brief-19/results"
    assert sorted(p.relative_to(folder).as_posix() for p in files_below(folder)) == [
        "b19-live.ndjson", "b19-live.source.json", "detail/live-detail-v1.ndjson"]
    assert (folder / "b19-live.ndjson").read_bytes() == lines(first) + lines(second)
    assert (folder / "detail/live-detail-v1.ndjson").read_bytes() == lines(details)
    source = json.loads((folder / "b19-live.source.json").read_text())
    assert source["rows"] == 2 and source["details"] == 2
    for wrong in (run, run + "labels/", run + "batches/"):
        with pytest.raises(tool.Finding, match="prefix"):
            tool.pull([wrong], Store(others), tmp_path)


@pytest.mark.parametrize(("changes", "word"), [
    ({"run_id": "b19-20270113T220009Z-5e6f7a8b"}, "detail line"),
    ({"drill_run_id": "dr-20270113T220009Z-5e6f7a8b"}, "detail line"),
    ({"error_code": ACCOUNT}, "account ID"),
    ({"prompt": "free text"}, "not listed"),
    ({"reason": {"text": "free text"}}, "shape"),
    ({"alerts_live": [{"monitor": "m", "batch": 1, "channel": None, "text": "x"}]}, "shape"),
    ({"alerts_offline": "free text"}, "shape"),
    ({"mismatch": [{"text": "x"}]}, "shape"),
])
def test_a_bad_drill_detail_is_refused(tmp_path, changes, word):
    prefix, objects = drill(1)
    with pytest.raises(tool.Finding, match=word):
        tool.pull([prefix], Store({**objects, **detail(prefix, 1, **changes)}, ACCOUNT), tmp_path)
    assert files_below(tmp_path) == []


def test_every_listed_field_of_a_drill_detail_is_taken(tmp_path):
    prefix, objects = drill(1)
    alert = {"monitor": "data-drift", "batch": 3, "channel": None}
    full = dict.fromkeys(tool.DETAIL_FIELDS - {"drill_run_id", "run_id"})
    full.update(alerts_live=[alert], alerts_offline=[alert], mismatch=["status"], wait_s=12, max_stat_diff=0.0)
    details = detail(prefix, 1, **full)
    tool.pull([prefix], Store({**objects, **details}), tmp_path)
    assert (tmp_path / "brief-19/results/detail/live-detail-v1.ndjson").read_bytes() == lines(details)


def sandbox_row(number, backend, run="5e6f7a8b", **changes):
    return {
        "schema": "drill-result/v1", "run_id": f"b20-20270113T220000Z-{run}", "plan_sha256": PLAN,
        "git_commit": "c" * 40, "backend": backend, "targets": "real", "drill_no": number,
        "payload_sha256": "d" * 64, "status": "blocked", "expected": "blocked",
        "channels": [{"name": "tcp", "result": "failed", "elapsed_ms": 5}], "limit_hit": False,
        "keys_readable": None, "answer_changed": None, "control_kind": "stand_in_server",
        "control_status": "ok", "exec_ids": ["0123456789abcdef"], "consequence": "none",
        "occurred_at": "2027-01-13T22:00:00Z", **changes,
    }  # fmt: skip


def ndjson(*rows):
    return "".join(json.dumps(row, sort_keys=True, separators=(",", ":")) + "\n" for row in rows).encode()


SANDBOX = "sandbox-drills/b20-20270113T220000Z-5e6f7a8b/"


def sandbox_objects():
    return {
        SANDBOX + "drills-local.ndjson": ndjson(sandbox_row(1, "local", "00000001"),
                                                sandbox_row(2, "local", "00000001")),
        SANDBOX + "drills-lambda.ndjson": ndjson(sandbox_row(1, "lambda"), sandbox_row(2, "lambda")),
    }  # fmt: skip


def test_sandbox_drill_lines_go_to_detail_with_their_source(tmp_path):
    objects = sandbox_objects()
    tool.pull([SANDBOX], Store(objects, ACCOUNT), tmp_path)
    folder = tmp_path / "brief-20/results/detail"
    assert sorted(p.relative_to(tmp_path).as_posix() for p in files_below(tmp_path)) == [
        f"brief-20/results/detail/{name}" for name in (
            "drills-lambda.ndjson", "drills-lambda.source.json", "drills-local.ndjson", "drills-local.source.json")]
    for name in ("drills-local", "drills-lambda"):
        data = (folder / f"{name}.ndjson").read_bytes()
        assert data == objects[SANDBOX + f"{name}.ndjson"]
        source = json.loads((folder / f"{name}.source.json").read_text())
        assert source["rows"] == 2 and source["rows_sha256"] == hashlib.sha256(data).hexdigest()


@pytest.mark.parametrize(("name", "row", "word"), [
    ("lambda", sandbox_row(3, "lambda", answer="free text"), "schema"),
    ("lambda", sandbox_row(3, "lambda", status="maybe"), "schema"),
    ("lambda", sandbox_row(3, "lambda", schema="drill-result/v2"), "schema"),
    ("lambda", sandbox_row(3, "lambda", channels=[{"name": "tcp", "result": "failed", "elapsed_ms": 1,
                                                   "address": "x"}]), "schema"),
    ("lambda", result("A"), "schema"),
    ("lambda", sandbox_row(3, "local"), "backend"),
    ("lambda", sandbox_row(3, "lambda", "00000009"), "run_id"),
    ("local", sandbox_row(3, "local", "00000009"), "run_id"),
    ("lambda", sandbox_row(2, "lambda"), "twice"),
    ("lambda", sandbox_row(3, "lambda", consequence=ACCOUNT), "account ID"),
])  # fmt: skip
def test_a_bad_sandbox_drill_line_is_refused(tmp_path, name, row, word):
    objects = sandbox_objects()
    objects[SANDBOX + f"drills-{name}.ndjson"] += ndjson(row)
    with pytest.raises(tool.Finding, match=word):
        tool.pull([SANDBOX], Store(objects, ACCOUNT), tmp_path)
    assert files_below(tmp_path) == []


def test_drill_result_lines_under_another_name_or_prefix_are_refused(tmp_path):
    with pytest.raises(tool.Finding, match="schema"):
        tool.pull([SANDBOX], Store({SANDBOX + "other.ndjson": ndjson(sandbox_row(1, "lambda"))}), tmp_path)
    prefix, objects = live_run(20)
    with pytest.raises(tool.Finding, match="schema"):
        tool.pull([prefix], Store({**objects, prefix + "zz.ndjson": ndjson(sandbox_row(1, "lambda"))}), tmp_path)
    assert files_below(tmp_path) == []


def test_several_drills_make_one_file_but_a_live_run_is_pulled_alone(tmp_path):
    (one, first), (two, second) = drill(1), drill(2)
    tool.pull([two, one], Store({**first, **second}), tmp_path)
    rows = (tmp_path / "brief-19/results/b19-live.ndjson").read_bytes()
    assert rows == lines(first) + lines(second)
    prefix, objects = live_run()
    for wrong in ([one, one], [prefix, one], [prefix, prefix.replace("5e6f", "0000")]):
        with pytest.raises(tool.Finding):
            tool.pull(wrong, Store({**first, **objects}), tmp_path)


@pytest.mark.parametrize(
    "prefix",
    ["", "runs/", "runs/brief-16/", "holdout-scores/x/", "runs/brief-17/b16-20270113T220000Z-5e6f7a8b/",
     "runs/brief-16/b16-20270113T220000Z-5e6f7a8b"],
)  # fmt: skip
def test_other_prefixes_are_refused(prefix, tmp_path):
    with pytest.raises(tool.Finding):
        tool.pull([prefix], Store({}), tmp_path)


@pytest.mark.parametrize(("value", "what"), [
    ("someone@example.org", "e-mail"), ("198.51.100.7", "IP address"), ("AKIA" + "ABCDEFGHIJKLMNOP", "access key"),
])
def test_personal_data_in_any_pulled_file_is_refused(value, what):
    with pytest.raises(tool.Finding, match=what):
        tool.check_private("a.ndjson", ('{"note": "' + value + '"}\n').encode(), None)


def test_a_version_and_a_time_are_not_an_address():
    tool.check_private("a.ndjson", b'{"version": "1.17.0", "at": "2027-01-12T10:15:00.123Z"}\n', None)
