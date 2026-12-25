"""brief-16/ops/teardown.py with a stand-in for the AWS CLI. Without the flag it may only read."""

import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

BRIEF = Path(__file__).resolve().parents[1]
FAKE_ACCOUNT = "0" * 12
spec = importlib.util.spec_from_file_location("ops_teardown", BRIEF / "ops/teardown.py")
teardown = importlib.util.module_from_spec(spec)
spec.loader.exec_module(teardown)

READS = ("get-", "list-", "describe-")


class FakeCli:
    def __init__(self, answers=None, refused=()):
        self.answers = {"get-caller-identity": {"Account": FAKE_ACCOUNT}, **(answers or {})}
        self.refused, self.calls, self.deleted = refused, [], []

    def __call__(self, command, **_):
        operation = command[2]
        self.calls.append(operation)
        if operation in self.refused:
            return SimpleNamespace(returncode=254, stdout="", stderr=f"AccessDenied for account {FAKE_ACCOUNT}")
        if operation == "delete-objects":
            path = command[command.index("--delete") + 1].removeprefix("file://")
            self.deleted += json.loads(Path(path).read_text(encoding="utf-8"))["Objects"]
        return SimpleNamespace(returncode=0, stdout=json.dumps(self.answers.get(operation, {})), stderr="")

    @property
    def writes(self):
        return [name for name in self.calls if not name.startswith(READS)]


def run(cli, tmp_path, *arguments):
    return teardown.main(list(arguments), teardown.Aws(cli, "aws"), tmp_path / "scratch")


VERSIONS = {
    "Versions": [{"Key": f"runs/{n}", "VersionId": f"v{n}"} for n in range(600)],
    "DeleteMarkers": [{"Key": "drill/x", "VersionId": "m1"}],
}


def test_nothing_left(tmp_path, capsys):
    cli = FakeCli()
    assert run(cli, tmp_path) == 0
    assert "Nothing is left." in capsys.readouterr().out
    assert cli.writes == []


def test_leftovers_are_named_and_masked(tmp_path, capsys):
    cli = FakeCli({
        "describe-log-groups": {"logGroups": [{"logGroupName": "/aws/lambda/rl-ds-probe-alarm"}]},
        "describe-alarms": {"MetricAlarms": [{"AlarmName": "rl-ds-model-errors"}], "CompositeAlarms": []},
        "describe-parameters": {"Parameters": [{"Name": "/rl/ds/model/enabled"}]},
        "list-buckets": {"Buckets": [{"Name": f"rl-ds-runs-{FAKE_ACCOUNT}-eu-north-1"}, {"Name": "other"}]},
        "list-object-versions": VERSIONS,
        "list-tables": {"TableNames": ["rl-ds-locks", "rl-data-locks"]},
        "describe-anomaly-detectors": {"AnomalyDetectors": [
            {"SingleMetricAnomalyDetector": {"Namespace": "RL/DS", "MetricName": "psi"}},
            {"SingleMetricAnomalyDetector": {"Namespace": "AWS/Lambda", "MetricName": "Errors"}}]},
    })
    assert run(cli, tmp_path) == 3
    text = capsys.readouterr().out
    for part in ("rl-ds-probe-alarm", "rl-ds-model-errors", "/rl/ds/model/enabled", "600 versions, 1 delete markers",
                 "rl-ds-locks", "RL/DS psi"):
        assert part in text
    assert "rl-data-locks" not in text and "other" not in text and "AWS/Lambda" not in text
    assert FAKE_ACCOUNT not in text
    assert cli.writes == []


def test_a_check_that_could_not_run_is_not_a_zero(tmp_path, capsys):
    cli = FakeCli(refused=("describe-alarms",))
    assert run(cli, tmp_path) == 2
    text = capsys.readouterr().out
    assert "alarms: NOT CHECKED" in text and "Nothing is left" not in text and FAKE_ACCOUNT not in text


def test_empty_without_the_flag_only_counts(tmp_path, capsys):
    cli = FakeCli({"list-object-versions": VERSIONS})
    assert run(cli, tmp_path, "empty", "--bucket", "runs") == 0
    text = capsys.readouterr().out
    assert "601 versions" in text and "runs/: 600" in text and "Nothing was deleted" in text
    assert cli.writes == [] and cli.deleted == []


def test_empty_with_the_flag_deletes_every_version(tmp_path):
    cli = FakeCli({"list-object-versions": VERSIONS,
                   "list-multipart-uploads": {"Uploads": [{"Key": "runs/u", "UploadId": "u1"}]}})
    assert run(cli, tmp_path, "empty", "--bucket", "runs", "--delete-all-versions-of", "runs") == 0
    assert len(cli.deleted) == 601 and {"Key": "drill/x", "VersionId": "m1"} in cli.deleted
    assert cli.writes == ["delete-objects", "delete-objects", "abort-multipart-upload"]


def test_the_flag_must_name_the_same_bucket(tmp_path):
    cli = FakeCli({"list-object-versions": VERSIONS})
    with pytest.raises(SystemExit):
        run(cli, tmp_path, "empty", "--bucket", "runs", "--delete-all-versions-of", "registry")
    assert cli.calls == []


def test_a_partly_refused_delete_is_an_error(tmp_path, capsys):
    cli = FakeCli({"list-object-versions": VERSIONS,
                   "delete-objects": {"Errors": [{"Key": "runs/0", "Code": "AccessDenied"}]}})
    assert run(cli, tmp_path, "empty", "--bucket", "runs", "--delete-all-versions-of", "runs") == 1
    assert "1 objects were not deleted" in capsys.readouterr().err


def test_windows_path_for_a_windows_cli():
    def wslpath(command, **_):
        assert command[:2] == ["wslpath", "-w"]
        return SimpleNamespace(stdout="C:\\x\\delete.json\n")

    assert teardown.cli_path("aws.exe", Path("/mnt/c/x/delete.json"), wslpath) == "C:\\x\\delete.json"
    assert teardown.cli_path("aws", Path("/x"), None) == str(Path("/x"))
