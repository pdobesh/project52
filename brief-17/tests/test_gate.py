import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from b17_release import gate  # noqa: E402
from b17_release.common import InvokeError  # noqa: E402

SHA = "a" * 64


def tasks(n=200):
    return [{"task_id": f"{i:016x}"} for i in range(n)]


class Model:
    """Answers correctly for the first `correct` tasks; `bad` alters the first row."""

    def __init__(self, correct, bad=None):
        self.correct, self.bad, self.calls = correct, bad or {}, 0

    def invoke(self, function, qualifier, payload):
        self.calls += 1
        if self.bad.get("error"):
            raise InvokeError("boom")
        task_id = payload["tasks"][0]["task_id"]
        row = {"task_id": task_id, "fallback": False, "executed_version": qualifier,
               "artefact_sha256": SHA,
               "pred": "crash_loop" if int(task_id, 16) < self.correct else "queue_lag"}
        row.update(self.bad)
        return {"executed_version": row["executed_version"], "results": [row], "log_key": "k"}


def evaluate(model, p0=170 / 200):
    labels = {t["task_id"]: "crash_loop" for t in tasks()}
    return gate.evaluate(model, "7", SHA, tasks(), labels, p0)


def test_threshold_of_the_brief():
    assert gate.threshold(200, 170 / 200) == 157
    assert gate.threshold(3, 0.5) == -1


def test_boundary():
    assert evaluate(Model(158))["passed"]
    assert evaluate(Model(157))["reason"] == "too_few_correct"


def test_each_rejection_reason():
    cases = {"invocation_error": {"error": True}, "fallback": {"fallback": True},
             "wrong_version": {"executed_version": "6"},
             "wrong_artefact": {"artefact_sha256": "b" * 64},
             "bad_response": {"task_id": "f" * 16}}
    for reason, bad in cases.items():
        result = evaluate(Model(200, bad))
        assert (result["passed"], result["reason"]) == (False, reason), reason


def test_p0_source():
    def manifest(name, taskset, correct):
        return {"artefact_sha256": name, "taskset_sha256": taskset,
                "metrics": {"oof_correct": correct, "oof_n": 100}}

    candidate = manifest("c", "t", 50)
    assert gate.choose_p0(candidate, manifest("a", "t", 90)) == (0.9, "a")
    assert gate.choose_p0(candidate, manifest("a", "other", 90)) == (0.5, "c")
    assert gate.choose_p0(candidate, None) == (0.5, "c")


def test_only_golden_labels_are_read():
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "labels.ndjson"
        path.write_text("".join(json.dumps({"task_id": t, "label_observed": "x"}) + "\n"
                                for t in ("a", "b", "c")), encoding="utf-8")
        assert gate.read_golden_labels(path, ["b"]) == {"b": "x"}
        try:
            gate.read_golden_labels(path, ["z"])
        except ValueError:
            pass
        else:
            raise AssertionError("missing label accepted")


if __name__ == "__main__":
    for name, test in list(globals().items()):
        if name.startswith("test_"):
            test()
            print("ok", name)
