"""The Lambda handler against a fake S3, SSM and CloudWatch. No boto3, no network, a stand-in detector."""

import copy
import datetime
import hashlib
import io
import json
import re
from pathlib import Path

import pytest

from b19_monitor import handler

BUCKET = "rl-ds-runs-<ACCT>-eu-north-1"
NOW = datetime.datetime(2027, 3, 1, 12, 0, 0, tzinfo=datetime.timezone.utc)
THRESHOLDS = {"sha256": "1" * 64}
REFERENCE = {"sha256": "2" * 64}
RUN = "dr-20270301T110000Z-0000000a"
OTHER = "dr-20270301T113000Z-0000000b"


class ClientError(Exception):
    def __init__(self, code):
        super().__init__(code)
        self.response = {"Error": {"Code": code}}


class FakeS3:
    def __init__(self, page_size=1000):
        self.objects = {}
        self.writes = []
        self.page_size = page_size
        self.fail = {}

    def seed(self, key, body, modified=NOW):
        self.objects[key] = (body, hashlib.md5(body).hexdigest(), modified)

    def get_object(self, Bucket, Key):
        if Key in self.fail:
            raise ClientError(self.fail[Key])
        if Key not in self.objects:
            raise ClientError("NoSuchKey")
        body, etag, modified = self.objects[Key]
        return {"Body": io.BytesIO(body), "ETag": etag, "LastModified": modified}

    def put_object(self, Bucket, Key, Body, IfNoneMatch=None, IfMatch=None):
        if IfNoneMatch == "*" and Key in self.objects:
            raise ClientError("PreconditionFailed")
        if IfMatch is not None and self.objects.get(Key, (None, None))[1] != IfMatch:
            raise ClientError("PreconditionFailed")
        self.seed(Key, Body)
        self.writes.append(Key)
        return {"ETag": self.objects[Key][1]}

    def list_objects_v2(self, Bucket, Prefix, Delimiter=None, ContinuationToken="0", MaxKeys=None):
        if Delimiter is None:
            found = sorted(key for key in self.objects if key.startswith(Prefix))[:MaxKeys]
            return {"Contents": [{"Key": key} for key in found], "IsTruncated": False}
        names = sorted({Prefix + key[len(Prefix):].split(Delimiter)[0] + Delimiter
                        for key in self.objects if key.startswith(Prefix)})
        start = int(ContinuationToken)
        end = start + self.page_size
        page = {"CommonPrefixes": [{"Prefix": name} for name in names[start:end]], "IsTruncated": end < len(names)}
        if end < len(names):
            page["NextContinuationToken"] = str(end)
        return page


class FakeSSM:
    def __init__(self, value="true"):
        self.value = value
        self.reads = 0

    def get_parameter(self, Name):
        assert Name == "/rl/ds/monitor/enabled"
        self.reads += 1
        value = self.value(self.reads) if callable(self.value) else self.value
        if value is None:
            raise ClientError("ParameterNotFound")
        return {"Parameter": {"Value": value}}


class FakeCloudWatch:
    def __init__(self):
        self.sent = []
        self.fail = False

    def put_metric_data(self, Namespace, MetricData):
        assert Namespace == "RL/DS"
        if self.fail:
            raise ClientError("Throttling")
        assert all("Dimensions" not in item for item in MetricData)
        self.sent.append({item["MetricName"]: item["Value"] for item in MetricData})


def process_batch(batch_no, rows, label_rows, state, thresholds, reference):
    """Stand-in: the state depends on every row and label so far, and some batches raise an alarm."""
    state = copy.deepcopy(state) or {"next_batch": 0, "total": 0.0}
    assert state["next_batch"] == batch_no
    assert [row["batch"] for row in rows] == [batch_no] * len(rows)
    assert [row["batch"] for row in label_rows] == ([batch_no - 3] * len(rows) if batch_no >= 3 else [])
    state["next_batch"] += 1
    state["total"] += sum(row["value"] for row in rows) + 0.5 * sum(row["value"] for row in label_rows)
    alarms = []
    if batch_no % 11 == 10:
        alarms.append({"batch": batch_no, "monitor": "data-drift", "channel": "x_01", "statistic": state["total"]})
    if batch_no == 17:
        alarms.append({"batch": batch_no, "monitor": "accuracy", "channel": "error_rate", "statistic": 7.0})
    return state, alarms


def seed_run(s3, run_id=RUN, n_batches=60, modified=NOW, **overrides):
    objects = []
    for kind in ("batches", "labels"):
        for b in range(n_batches):
            body = b"".join(handler._dumps({"batch": b, "value": 0.1 * (b + i)}) for i in range(3))
            path = f"{kind}/batch-{b:02d}.ndjson"
            s3.seed(f"drill/{run_id}/{path}", body)
            objects.append({"path": path, "sha256": hashlib.sha256(body).hexdigest()})
    index = {"schema": "b19-drill-index/v1", "drill_run_id": run_id, "n_batches": n_batches, "objects": objects,
             "thresholds_sha256": THRESHOLDS["sha256"], "reference_sha256": REFERENCE["sha256"], **overrides}
    s3.seed(f"drill/{run_id}/index.json", handler._dumps(index), modified)


def make(s3, ssm=None, cloudwatch=None):
    return handler.Monitor(
        s3, ssm or FakeSSM(), cloudwatch or FakeCloudWatch(), bucket=BUCKET, package_sha256="3" * 64,
        plan_sha256="4" * 64, load=lambda: (process_batch, THRESHOLDS, REFERENCE), now=lambda: NOW,
    )


def plenty():
    return 300_000


def result_of(s3, run_id=RUN):
    return json.loads(s3.objects[f"monitor/{run_id}/result.json"][0])


def test_full_run():
    s3, cloudwatch = FakeS3(), FakeCloudWatch()
    seed_run(s3)
    assert make(s3, cloudwatch=cloudwatch).invoke(plenty) == {"status": "ok", "runs": 1}
    result = result_of(s3)
    assert result["status"] == "done" and result["n_batches"] == 60
    assert result["n_alerts"] == {"data-drift": 5, "prediction-drift": 0, "accuracy": 1}
    assert result["first_alarm"]["data-drift"] == {"batch": 10, "channel": "x_01"}
    assert result["first_alarm"]["prediction-drift"] is None
    alerts = s3.objects[f"monitor/{RUN}/alerts.ndjson"][0]
    assert result["alerts_sha256"] == hashlib.sha256(alerts).hexdigest()
    assert cloudwatch.sent == [
        {"DataDriftAlerts": 5, "PredictionDriftAlerts": 0, "AccuracyAlerts": 1},
        {"DataDriftAlerts": 0, "PredictionDriftAlerts": 0, "AccuracyAlerts": 0, "MonitorHeartbeat": 1},
    ]
    assert not any(key.startswith("drill/") for key in s3.writes)


def test_processed_run_is_not_repeated_and_empty_invocation_sends_heartbeat():
    s3, cloudwatch = FakeS3(), FakeCloudWatch()
    seed_run(s3)
    make(s3).invoke(plenty)
    writes = len(s3.writes)
    make(s3, cloudwatch=cloudwatch).invoke(plenty)
    assert len(s3.writes) == writes
    assert [sent["MonitorHeartbeat"] for sent in cloudwatch.sent] == [1]


@pytest.mark.parametrize("stop_after", [7, 20, 41])
def test_interrupted_run_equals_one_pass(stop_after):
    whole, split = FakeS3(), FakeS3()
    seed_run(whole)
    seed_run(split)
    make(whole).invoke(plenty)
    # One read of the clock before the run, then one before each batch.
    calls = iter([300_000] * (stop_after + 1))
    make(split).invoke(lambda: next(calls, 1_000))
    assert f"monitor/{RUN}/result.json" not in split.objects
    assert json.loads(split.objects[f"monitor/{RUN}/state.json"][0])["next_batch"] == stop_after
    make(split).invoke(plenty)
    assert split.objects[f"monitor/{RUN}/alerts.ndjson"][0] == whole.objects[f"monitor/{RUN}/alerts.ndjson"][0]
    assert result_of(split) == result_of(whole)


def test_second_invocation_gets_412_and_leaves_the_run():
    s3, cloudwatch = FakeS3(), FakeCloudWatch()
    seed_run(s3)
    key = f"monitor/{RUN}/state.json"

    def racing(*args):
        if key not in s3.objects:
            s3.seed(key, b"{}\n")
        return process_batch(*args)

    monitor = make(s3, cloudwatch=cloudwatch)
    real_get = s3.get_object
    s3.get_object = lambda Bucket, Key: (_ for _ in ()).throw(ClientError("NoSuchKey")) if Key == key \
        else real_get(Bucket, Key)
    monitor.load = lambda: (racing, THRESHOLDS, REFERENCE)
    assert monitor.invoke(plenty)["runs"] == 0
    assert f"monitor/{RUN}/result.json" not in s3.objects
    assert all("MonitorHeartbeat" in sent for sent in cloudwatch.sent)


def test_run_without_index_is_skipped():
    s3 = FakeS3()
    s3.seed(f"drill/{RUN}/batches/batch-00.ndjson", b"{}\n")
    s3.seed("drill/not-a-run/index.json", b"{}\n")
    assert make(s3).invoke(plenty)["runs"] == 0
    assert s3.writes == []


def test_expired_run_gets_no_result():
    s3 = FakeS3()
    seed_run(s3, modified=NOW - datetime.timedelta(hours=3))
    assert make(s3).invoke(plenty)["runs"] == 0
    assert s3.writes == []


def test_listing_is_paginated():
    s3 = FakeS3(page_size=1)
    seed_run(s3, RUN, n_batches=4)
    seed_run(s3, OTHER, n_batches=4)
    assert make(s3).invoke(plenty)["runs"] == 2


@pytest.mark.parametrize("defect, reason", [
    ({"thresholds_sha256": "9" * 64}, "thresholds_mismatch"),
    ({"n_batches": 61}, "index_shape"),
    ({"objects": []}, "index_incomplete"),
])
def test_bad_index_is_rejected(defect, reason):
    s3 = FakeS3()
    seed_run(s3, **{"n_batches": 4, **defect})
    make(s3).invoke(plenty)
    assert (result_of(s3)["status"], result_of(s3)["reason"]) == ("rejected", reason)


def test_bad_hash_rejects_one_run_and_the_next_one_passes():
    s3, cloudwatch = FakeS3(), FakeCloudWatch()
    seed_run(s3, RUN, n_batches=4)
    seed_run(s3, OTHER, n_batches=4)
    s3.seed(f"drill/{RUN}/batches/batch-02.ndjson", b"{}\n")
    make(s3, cloudwatch=cloudwatch).invoke(plenty)
    assert result_of(s3)["reason"] == "hash_mismatch"
    assert result_of(s3, OTHER)["status"] == "done"
    assert cloudwatch.sent[-1]["MonitorHeartbeat"] == 1


def test_transient_error_leaves_no_result_and_no_heartbeat():
    s3, cloudwatch = FakeS3(), FakeCloudWatch()
    seed_run(s3, RUN, n_batches=4)
    seed_run(s3, OTHER, n_batches=4)
    s3.fail[f"drill/{RUN}/batches/batch-01.ndjson"] = "SlowDown"
    with pytest.raises(RuntimeError):
        make(s3, cloudwatch=cloudwatch).invoke(plenty)
    assert f"monitor/{RUN}/result.json" not in s3.objects
    assert result_of(s3, OTHER)["status"] == "done"
    assert not any("MonitorHeartbeat" in sent for sent in cloudwatch.sent)


def test_crash_at_the_metrics_is_repeated_without_losing_alerts():
    s3, cloudwatch = FakeS3(), FakeCloudWatch()
    seed_run(s3)
    cloudwatch.fail = True
    with pytest.raises(RuntimeError):
        make(s3, cloudwatch=cloudwatch).invoke(plenty)
    assert f"monitor/{RUN}/result.json" not in s3.objects
    cloudwatch.fail = False
    make(s3, cloudwatch=cloudwatch).invoke(plenty)
    assert cloudwatch.sent[0]["DataDriftAlerts"] == 5
    assert result_of(s3)["n_alerts"]["data-drift"] == 5


@pytest.mark.parametrize("value", ["false", "True", "1", "", None])
def test_switch_off_writes_and_sends_nothing(value):
    s3, cloudwatch = FakeS3(), FakeCloudWatch()
    seed_run(s3, n_batches=4)
    assert make(s3, FakeSSM(value), cloudwatch).invoke(plenty) == {"status": "off"}
    assert s3.writes == [] and cloudwatch.sent == []


def switched_off_from(s3, cloudwatch, n_writes):
    """On until `n_writes` objects were written and metric calls made, then off."""
    return FakeSSM(lambda read: "true" if len(s3.writes) + len(cloudwatch.sent) < n_writes else "false")


# A run of 4 batches with SAVE_EVERY 2: state, state, alerts, metrics, result, heartbeat.
@pytest.mark.parametrize("n_writes", range(6))
def test_switched_off_during_a_run_stops_every_later_write(monkeypatch, n_writes):
    monkeypatch.setattr(handler, "SAVE_EVERY", 2)
    s3, cloudwatch = FakeS3(), FakeCloudWatch()
    seed_run(s3, n_batches=4)
    ssm = switched_off_from(s3, cloudwatch, n_writes)
    assert make(s3, ssm, cloudwatch).invoke(plenty) == {"status": "off"}
    assert len(s3.writes) + len(cloudwatch.sent) == n_writes


def test_switched_off_while_computing_writes_nothing():
    s3, cloudwatch, ssm = FakeS3(), FakeCloudWatch(), FakeSSM()
    seed_run(s3, n_batches=4)

    def switching(batch_no, *args):
        ssm.value = "false"
        return process_batch(batch_no, *args)

    monitor = make(s3, ssm, cloudwatch)
    monitor.load = lambda: (switching, THRESHOLDS, REFERENCE)
    assert monitor.invoke(plenty) == {"status": "off"}
    assert s3.writes == [] and cloudwatch.sent == []


def test_switched_off_when_out_of_time_saves_no_state():
    s3, ssm = FakeS3(), FakeSSM(lambda read: "true" if read <= 2 else "false")
    seed_run(s3, n_batches=4)
    calls = iter([300_000] * 3)
    assert make(s3, ssm).invoke(lambda: next(calls, 1_000)) == {"status": "off"}
    assert s3.writes == []


def test_switched_off_before_a_rejection_writes_no_result():
    s3, cloudwatch = FakeS3(), FakeCloudWatch()
    seed_run(s3, n_batches=4, thresholds_sha256="9" * 64)
    ssm = FakeSSM(lambda read: "true" if read <= 2 else None)
    assert make(s3, ssm, cloudwatch).invoke(plenty) == {"status": "off"}
    assert s3.writes == [] and cloudwatch.sent == []


@pytest.mark.parametrize("kind, line", [
    ("batches", b"1"), ("batches", b"[]"), ("batches", b'"row"'), ("batches", b"null"), ("labels", b"7"),
])
def test_a_row_that_is_no_object_rejects_the_run(kind, line):
    s3, cloudwatch = FakeS3(), FakeCloudWatch()
    seed_run(s3, n_batches=4)
    index = json.loads(s3.objects[f"drill/{RUN}/index.json"][0])
    body = line + b"\n"
    s3.seed(f"drill/{RUN}/{kind}/batch-00.ndjson", body)
    for item in index["objects"]:
        if item["path"] == f"{kind}/batch-00.ndjson":
            item["sha256"] = hashlib.sha256(body).hexdigest()
    s3.seed(f"drill/{RUN}/index.json", handler._dumps(index))
    make(s3, cloudwatch=cloudwatch).invoke(plenty)
    assert (result_of(s3)["status"], result_of(s3)["reason"]) == ("rejected", "row_shape")
    assert cloudwatch.sent[-1]["MonitorHeartbeat"] == 1


def test_a_number_too_large_for_the_detectors_rejects_the_run():
    s3 = FakeS3()
    seed_run(s3, n_batches=4)

    def overflowing(*args):
        return float(10 ** 400)

    monitor = make(s3)
    monitor.load = lambda: (overflowing, THRESHOLDS, REFERENCE)
    monitor.invoke(plenty)
    assert result_of(s3)["reason"] == "batch_rejected"


def test_state_of_other_inputs_is_discarded():
    s3 = FakeS3()
    seed_run(s3, n_batches=4)
    stale = {"schema": handler.STATE_SCHEMA, "index_sha256": "0" * 64, "next_batch": 3}
    s3.seed(f"monitor/{RUN}/state.json", handler._dumps(stale))
    make(s3).invoke(plenty)
    assert result_of(s3)["status"] == "done"


def test_logs_hold_no_bucket_name(capsys):
    s3 = FakeS3()
    seed_run(s3, n_batches=4)
    make(s3).invoke(plenty)
    assert BUCKET not in capsys.readouterr().out


def test_stack_text_rules():
    """What a mocked Terraform test cannot see."""
    stack = Path(__file__).resolve().parent.parent / "infra" / "19-monitor"
    text = "\n".join(path.read_text(encoding="utf-8") for path in sorted(stack.glob("*.tf")))
    assert re.search(r"ignore_changes\s*=\s*\[value\]", text)
    assert len(re.findall(r'resource "aws_cloudwatch_metric_alarm"', text)) == 1
    for banned in ("reserved_concurrent_executions", "aws_scheduler", "aws_s3_bucket_notification", "aws_iam_"):
        assert banned not in text


def test_live_equals_offline_with_the_real_monitor(tmp_path):
    """The stub stream through the handler gives the alerts of the offline run."""
    from b19_monitor import canonical, monitor, reference, scorer
    from b19_score import build_reference, offline, train_standin
    from b19_stream import generate

    taskset = "stream-stub-v1"
    tasks, labels = generate.generate_reference(taskset)
    train_standin.save(train_standin.train(tasks, labels), tmp_path / "model.json")
    model = scorer.load_model(tmp_path / "model.json")
    build_reference.save(build_reference.build(tasks, labels, model), tmp_path / "reference.json")
    summary = reference.load_reference(tmp_path / "reference.json")
    thresholds = monitor.DEFAULT_THRESHOLDS
    batches = list(generate.generate_stream(taskset, 0))
    expected, _ = offline.run_stream(iter(batches), model, summary, thresholds, taskset)
    assert expected, "stream 0 of the stub drifts and must alert"

    s3, objects = FakeS3(), []
    for batch_no, rows, due in offline.scored_batches(iter(batches), model, taskset):
        files = [(f"batches/batch-{batch_no:02d}.ndjson", rows)]
        if batch_no >= 3:
            files.append((f"labels/batch-{batch_no - 3:02d}.ndjson", due))
        for path, lines in files:
            body = b"".join(canonical.dumps_line(line) for line in lines)
            s3.seed(f"drill/{RUN}/{path}", body)
            objects.append({"path": path, "sha256": hashlib.sha256(body).hexdigest()})
    index = {"schema": "b19-drill-index/v1", "drill_run_id": RUN, "n_batches": len(batches), "objects": objects,
             "thresholds_sha256": thresholds["sha256"], "reference_sha256": summary["sha256"]}
    s3.seed(f"drill/{RUN}/index.json", handler._dumps(index))

    live = make(s3)
    live.load = lambda: (monitor.process_batch, thresholds, summary)
    live.invoke(plenty)
    lines = s3.objects[f"monitor/{RUN}/alerts.ndjson"][0].splitlines()
    assert [json.loads(line) for line in lines] == json.loads(json.dumps(expected))


def test_access_denied_is_a_missing_object_only_when_the_listing_has_none():
    s3 = FakeS3()
    s3.fail = {"monitor/x/result.json": "AccessDenied"}
    reader = handler.Monitor(s3, FakeSSM(), None, bucket="b")
    assert reader._get("monitor/x/result.json") is None
    s3.seed("monitor/x/result.json", b"{}")
    with pytest.raises(ClientError):
        reader._get("monitor/x/result.json")
