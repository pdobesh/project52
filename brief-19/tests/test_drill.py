import datetime
import importlib.util
import io
import json
from pathlib import Path

import jsonschema
import pytest

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("b19_drill", ROOT / "tools" / "drill.py")
drill = importlib.util.module_from_spec(spec)
spec.loader.exec_module(drill)

SCHEMA = json.loads((ROOT.parent / "brief-16" / "contracts" / "eval-result-v1.schema.json").read_text("utf-8"))
T0 = datetime.datetime(2027, 3, 1, 10, 0, tzinfo=datetime.timezone.utc)
DRILL_ID = "dr-20270301T100000Z-0123abcd"
RUN_ID = "b19-20270301T095500Z-89abcdef"
ALERT = {"monitor": "data-drift", "batch": 20, "channel": "x_03", "statistic": 7.5, "limit": 5.0}
META = {
    "mode": "eight", "position": 3, "stream_id": "feedfacefeedface", "alerts_offline": [ALERT],
    "taskset_sha256": "a" * 64, "plan_sha256": "b" * 64, "thresholds_sha256": "c" * 64,
    "reference_sha256": "d" * 64,
}
FILES = [b"{}\n" * 200] * 60


class S3Error(Exception):
    def __init__(self, code):
        super().__init__(code)
        self.response = {"Error": {"Code": code}}


class Clock:
    def __init__(self):
        self.moment = T0

    def now(self):
        return self.moment

    def sleep(self, seconds):
        self.moment += datetime.timedelta(seconds=seconds)


class FakeS3:
    """Plays the monitor too: `answer_after` seconds after the index it serves result.json and alerts."""

    def __init__(self, clock, answer_after=None, alerts=(ALERT,), fail_on=None, **result):
        self.clock, self.answer_after, self.fail_on = clock, answer_after, fail_on
        self.alerts = b"".join(drill.line(a) for a in alerts)
        self.result = result
        self.objects, self.order, self.written = {}, [], None

    def put_object(self, Bucket, Key, Body, IfNoneMatch=None):
        if self.fail_on and Key.endswith(self.fail_on):
            raise S3Error("AccessDenied")
        if IfNoneMatch and Key in self.objects:
            raise S3Error("PreconditionFailed")
        self.objects[Key] = Body
        self.order.append(Key)
        if Key.endswith("/index.json"):
            self.written = self.clock.now()

    def ready(self):
        return self.answer_after is not None and self.written is not None and (
            self.clock.now() - self.written).total_seconds() >= self.answer_after

    def list_objects_v2(self, Bucket, Prefix):
        there = self.ready() and not (Prefix.endswith("alerts.ndjson") and self.result.get("status") == "rejected")
        return {"Contents": [{"Key": Prefix}]} if there else {}

    def get_object(self, Bucket, Key):
        # As a role with ListBucket limited to a prefix may see it: a missing object is AccessDenied.
        ready = bool(self.list_objects_v2(Bucket, Key))
        if ready and Key.endswith("result.json"):
            result = {
                "status": "done", "reason": None, "n_batches": 60, "package_sha256": "e" * 64,
                "thresholds_sha256": META["thresholds_sha256"], "reference_sha256": META["reference_sha256"],
                "plan_sha256": META["plan_sha256"], "alerts_sha256": drill.sha256(self.alerts),
                "index_sha256": drill.sha256(self.objects[f"drill/{DRILL_ID}/index.json"]), **self.result,
            }
            return {"Body": io.BytesIO(drill.line(result))}
        if ready and Key.endswith("alerts.ndjson"):
            return {"Body": io.BytesIO(self.alerts)}
        raise S3Error("AccessDenied")

    def row(self):
        return json.loads(self.objects[f"drill/{DRILL_ID}/result/b19-live.ndjson"])


def run(s3, clock, mode="eight"):
    return drill.run_drill(s3, "bucket", {**META, "mode": mode}, FILES, FILES, RUN_ID, "abc",
                           now=clock.now, sleep=clock.sleep, drill_run_id=DRILL_ID)


def test_equal_alarms_are_correct_and_written_in_order():
    clock = Clock()
    s3 = FakeS3(clock, answer_after=600)
    row, detail = run(s3, clock)
    jsonschema.validate(row, SCHEMA)
    assert (row["outcome"], row["is_correct"], s3.row()) == ("correct", True, row)
    assert detail["wait_s"] == 600 and detail["mismatch"] == [] and detail["max_stat_diff"] == 0.0
    assert s3.order[0].endswith("result/b19-live.ndjson")
    assert s3.order[118].endswith("/index.json")
    assert len(s3.order) == 121


@pytest.mark.parametrize("alerts", [
    [{**ALERT, "batch": 21}], [{**ALERT, "channel": "x_04"}], [ALERT, {**ALERT, "batch": 22}], [],
])
def test_other_alarms_are_wrong(alerts):
    clock = Clock()
    row, detail = run(FakeS3(clock, answer_after=60, alerts=alerts), clock)
    assert (row["outcome"], row["is_correct"], detail["mismatch"]) == ("wrong", False, ["alerts"])


@pytest.mark.parametrize("change", [{"status": "rejected"}, {"n_batches": 59}, {"thresholds_sha256": "0" * 64},
                                    {"plan_sha256": "0" * 64}, {"alerts_sha256": "0" * 64}])
def test_wrong_status_or_hash_is_wrong(change):
    clock = Clock()
    row, detail = run(FakeS3(clock, answer_after=60, **change), clock)
    assert row["outcome"] == "wrong" and list(change)[0] in detail["mismatch"]


def test_a_statistic_difference_is_reported_but_does_not_decide():
    clock = Clock()
    row, detail = run(FakeS3(clock, answer_after=60, alerts=[{**ALERT, "statistic": 7.6}]), clock)
    assert row["is_correct"] and detail["max_stat_diff"] == pytest.approx(0.1 / 7.6)


@pytest.mark.parametrize("after, outcome", [(44 * 60, "correct"), (46 * 60, "no_answer")])
def test_waiting_ends_after_45_minutes(after, outcome):
    clock = Clock()
    row, _ = run(FakeS3(clock, answer_after=after), clock)
    assert row["outcome"] == outcome


@pytest.mark.parametrize("after, outcome", [(None, "correct"), (900, "wrong")])
def test_switch_off_wants_no_result(after, outcome):
    clock = Clock()
    row, _ = run(FakeS3(clock, answer_after=after), clock, mode="switch-off")
    assert (row["arm"], row["outcome"]) == ("switch-off", outcome)


def test_a_result_written_between_the_refused_get_and_the_listing():
    class Late(FakeS3):
        refused = 0

        def get_object(self, Bucket, Key):
            if Key.endswith("result.json") and not self.refused and self.ready():
                self.refused = 1
                raise S3Error("AccessDenied")
            return super().get_object(Bucket, Key)

    clock = Clock()
    s3 = Late(clock, answer_after=60)
    row, _ = run(s3, clock)
    assert (s3.refused, row["outcome"]) == (1, "correct")


def test_switch_off_looks_again_when_the_job_stood_still():
    clock = Clock()

    def stall(seconds):
        clock.sleep(3600)

    s3 = FakeS3(clock, answer_after=900)
    row, _ = drill.run_drill(s3, "bucket", {**META, "mode": "switch-off"}, FILES, FILES, RUN_ID, "abc",
                             now=clock.now, sleep=stall, drill_run_id=DRILL_ID)
    assert row["outcome"] == "wrong"


def test_a_broken_write_leaves_no_index_and_a_no_answer_row():
    clock = Clock()
    s3 = FakeS3(clock, fail_on="batches/batch-30.ndjson")
    with pytest.raises(S3Error):
        run(s3, clock)
    assert f"drill/{DRILL_ID}/index.json" not in s3.objects
    assert s3.row()["outcome"] == "no_answer"
    detail = json.loads(s3.objects[f"drill/{DRILL_ID}/result/live-detail-v1.ndjson"])
    assert detail["error_code"] == "AccessDenied"


def test_access_denied_on_an_object_that_is_there_is_not_a_missing_object():
    class Denied(FakeS3):
        def get_object(self, Bucket, Key):
            raise S3Error("AccessDenied")

    clock = Clock()
    s3 = Denied(clock, answer_after=60)
    with pytest.raises(S3Error):
        run(s3, clock, mode="switch-off")
    assert s3.row()["outcome"] == "no_answer"


def test_a_rejected_run_without_alerts_is_wrong_not_broken():
    clock = Clock()
    row, detail = run(FakeS3(clock, answer_after=60, status="rejected"), clock)
    assert row["outcome"] == "wrong" and detail["error_code"] is None
    assert detail["mismatch"] == ["status", "alerts_sha256"]


def test_prepare_writes_only_when_the_replay_equals_the_log(tmp_path, monkeypatch):
    """Stand-ins for data, model and replay: no stream of the task set is scored here."""
    from b19_monitor import monitor, reference, scorer
    from b19_score import offline, planfile
    from b19_stream import layout

    for name in ("stream_id", "split_of", "drift_type_of"):
        monkeypatch.setattr(layout, name, getattr(Layout, name))
    monkeypatch.setattr(reference, "load_reference", lambda path: {"sha256": "d" * 64})
    monkeypatch.setattr(monitor, "load_thresholds", lambda path: {"sha256": "c" * 64, "model_sha256": "e" * 64})
    monkeypatch.setattr(scorer, "load_model", lambda path, digest: None)
    monkeypatch.setattr(offline, "run_stream", lambda *args: ([ALERT], None))
    monkeypatch.setattr(drill, "rebuild", lambda s, model: ([], FILES, FILES))
    monkeypatch.setattr(drill, "check_manifest", lambda pairs, text: None)
    monkeypatch.setattr(drill, "ROOT", tmp_path)

    def refuse(split, **kwargs):
        raise planfile.PlanError("no tag")

    monkeypatch.setattr(planfile, "require_tag", refuse)
    with pytest.raises(planfile.PlanError):
        drill.prepare("eight", "3", tmp_path / "out")
    monkeypatch.setattr(planfile, "require_tag", lambda split, **kwargs: None)

    chosen = drill.select_streams(layout)[2]
    taskset = tmp_path / "fixtures" / "labsim" / "v1" / "stream-v1"
    log = tmp_path / "fixtures" / "drill-log" / "offline-alerts-v1.ndjson"
    for folder in (taskset, log.parent, tmp_path / "plan"):
        folder.mkdir(parents=True)
    for path in (taskset / "manifest.json", taskset / "SHA256SUMS", tmp_path / "plan" / "analysis-plan-v1.yaml"):
        path.write_bytes(b"x\n")

    log.write_bytes(drill.line({**ALERT, "batch": 21, "stream_id": chosen["stream_id"]}))
    with pytest.raises(drill.DrillError, match="differs"):
        drill.prepare("eight", "3", tmp_path / "out")
    assert not (tmp_path / "out").exists()

    log.write_bytes(drill.line({**ALERT, "stream_id": chosen["stream_id"]}))
    drill.prepare("eight", "3", tmp_path / "out")
    meta, batches, labels = drill.read_prepared(tmp_path / "out")
    assert (meta["position"], meta["stream_id"], batches, labels) == (3, chosen["stream_id"], FILES, FILES)
    with pytest.raises(drill.DrillError):
        drill.prepare("eight", "9", tmp_path / "out")


LEAKS = ("drift", "control", "covariate", "gradual", "broken", "class_mix", "concept", "unseen", "switch",
         "x_03", "stream", META["stream_id"])


def leaks(text):
    return [word for word in LEAKS if word in text.lower()]


def test_nothing_the_monitor_reads_names_the_drill():
    objects, index = drill.build_objects(FILES, FILES, DRILL_ID, "2027-03-01T10:00:00Z", "c" * 64, "d" * 64)
    again = drill.build_objects(FILES, FILES, DRILL_ID, "2027-03-01T10:00:00Z", "c" * 64, "d" * 64)
    assert (objects, index) == again
    assert len(json.loads(index)["objects"]) == 117
    assert leaks(index.decode() + " ".join(objects)) == []
    assert leaks(json.dumps({"stream_id": META["stream_id"]}))
    assert leaks("batches/drift-00.ndjson")


class Layout:
    @staticmethod
    def stream_id(taskset_id, s):
        return drill.sha256(f"{taskset_id}/stream/{s}".encode())[:16]

    @staticmethod
    def split_of(s):
        return "control_a" if s < 30 else "control_b" if s < 60 else "drift"

    @staticmethod
    def drift_type_of(s):
        types = ("covariate_shift", "gradual_ramp", "broken_feature", "class_mix", "concept_swap", "unseen_class")
        return None if s < 60 else types[(s - 60) // 20]


def test_selection_and_positions():
    chosen = drill.select_streams(Layout)
    assert [p["position"] for p in chosen] == list(range(1, 10))
    assert len({p["group"] for p in chosen[:8]}) == 8
    assert [p["stream_id"] for p in chosen[:8]] == sorted(p["stream_id"] for p in chosen[:8])
    assert chosen[8]["group"] == "covariate_shift"
    assert drill.positions_for("eight", 1) == list(range(1, 9))
    assert drill.positions_for("switch-off", 1) == [9]
    assert drill.positions_for("repeat-one", "4") == [4]
    for bad in ("0", "9", "x"):
        with pytest.raises(drill.DrillError):
            drill.positions_for("repeat-one", bad)


def test_workflow_proposal():
    text = (ROOT / "handover" / "drift-drills.yml").read_text("utf-8")
    assert text.count("id-token: write") == 1
    assert text.index("id-token: write") > text.index("\n  drill:")
    assert text.count("timeout-minutes:") == 3 and "max-parallel: 1" in text
    uses = [row.split("uses:")[1].split()[0] for row in text.splitlines() if "uses:" in row]
    assert uses and all(len(u.split("@")[1]) == 40 for u in uses)
    # No input or matrix value is pasted into the text of a command.
    commands = [row for row in text.splitlines() if "run:" in row or "python " in row]
    assert not any("${{" in row for row in commands)
