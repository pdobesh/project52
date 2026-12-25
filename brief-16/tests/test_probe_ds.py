"""The probe against fakes: what it refuses to send, that it cleans up, that nothing private is saved."""

import base64
import copy
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest
import yaml

BRIEF = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BRIEF / "tools"))

import probe_ds as probe

ACCOUNT = "1234" * 3  # made up, joined at run time
NOW = datetime(2027, 1, 5, 12, 0, tzinfo=timezone.utc)
DAY0 = [f"day0-{n:02d}" for n in range(1, 20)]


class AwsError(Exception):
    def __init__(self, code, message="refused"):
        super().__init__(message)
        self.response = {"Error": {"Code": code, "Message": message}}


class Client:
    def __init__(self, service, log, answers):
        self.service, self.log, self.answers = service, log, answers

    def __getattr__(self, operation):
        def call(**parameters):
            self.log.append((self.service, operation, parameters))
            if (self.service, operation) == ("sts", "get_caller_identity"):
                return {"Account": ACCOUNT}
            answer = self.answers.get(operation, {})
            if isinstance(answer, list):
                answer = answer.pop(0) if answer else {}
            if isinstance(answer, BaseException):
                raise answer
            return answer
        return call


def write(root, brief, tests):
    folder = root / f"brief-{brief}"
    folder.mkdir(parents=True, exist_ok=True)
    text = yaml.safe_dump({"version": 1, "brief": f"brief-{brief}", "tests": tests})
    (folder / "probe.yaml").write_text(text, encoding="utf-8")


def run(root, argv, **answers):
    log = []
    code = probe.main(argv, root=root, clients=lambda: lambda s: Client(s, log, answers), sleep=lambda s: None, now=NOW)
    saved = sorted((root / "brief-16/handover/probe").glob("*.json"))
    return code, [c[:2] for c in log if c[0] != "sts"], (json.loads(saved[-1].read_text("utf-8")) if saved else None)


READ = {"id": "vpcs", "wave": 1, "service": "ec2", "operation": "describe_vpcs", "parameters": {},
        "record": {"count": "Vpcs"}, "go": "An answer."}
ITEM = {"TableName": "rl-ds-locks", "Item": {"lock_id": {"S": "probe"}},
        "ConditionExpression": "attribute_not_exists(lock_id)"}
LOCK = {
    "id": "lock", "test": "a3-4", "wave": 2, "writes": True, "costs": True, "go": "The second write is refused.",
    "steps": [{"service": "dynamodb", "operation": "put_item", "parameters": ITEM},
              {"service": "dynamodb", "operation": "put_item", "parameters": ITEM,
               "expect": ["ConditionalCheckFailedException"]}],
    "cleanup": [{"service": "dynamodb", "operation": "delete_item",
                 "parameters": {"TableName": "rl-ds-locks", "Key": {"lock_id": {"S": "probe"}}}}],
}
ALLOWED = ["--wave", "2", "--run", "--allow-writes", "--allow-costs"]


def changed(test, **values):
    return {**copy.deepcopy(test), **values}


# The committed files

def test_all_probe_files_load():
    tests = probe.load()
    ids = [t["id"] for t in tests]
    assert [i[:7] for i in ids if i.startswith("day0-")] == DAY0
    assert all(t["wave"] == 1 and not t["writes"] and not t["costs"] for t in tests if t["id"].startswith("day0-"))


def test_day0_commands_are_in_the_runbook_and_the_reference():
    commands = [line[4:] for line in (BRIEF.parent / "reference-ds-stack.md").read_text("utf-8").splitlines()
                if line.startswith("aws ")]
    runbook = (BRIEF / "docs/runbook-probe.md").read_text("utf-8").replace("\\\n  ", "").replace("'", '"')
    assert len(commands) == 19
    for command in commands:
        assert f"day0 {command}".replace("\\`", "`") in runbook


# Listing

def test_list_sends_nothing(tmp_path, capsys):
    write(tmp_path, 16, [READ, LOCK])
    code = probe.main([], root=tmp_path, clients=lambda: pytest.fail("no client may be made"))
    out = capsys.readouterr().out
    assert code == 0 and "nothing was sent" in out and "WRITES, COSTS" in out


def test_shared_test_and_equal_read_run_once(tmp_path):
    write(tmp_path, 16, [READ, LOCK])
    write(tmp_path, 18, [{"id": "lock-18", "test": "a3-4", "runs_in": "brief-16"}])
    write(tmp_path, 20, [changed(READ, id="vpcs-20")])
    tests = probe.load(tmp_path)
    assert [(t["id"], t["briefs"]) for t in tests] == [
        ("vpcs", ["brief-16", "brief-20"]), ("lock", ["brief-16", "brief-18"])]


def test_two_definitions_of_one_test_are_refused(tmp_path):
    write(tmp_path, 16, [LOCK])
    write(tmp_path, 17, [changed(LOCK, id="lock-17", steps=LOCK["steps"][:1])])
    with pytest.raises(probe.ProbeError, match="defined differently"):
        probe.load(tmp_path)


# What is refused before the first call

def one_write(service, operation, parameters, **more):
    return changed(LOCK, steps=[{"service": service, "operation": operation, "parameters": parameters}], **more)


BUCKET = "rl-ds-probe-b18-${account_id}-eu-north-1"
FUNCTION = {"FunctionName": "rl-ds-probe-lambda", "Role": "arn:aws:iam::${account_id}:role/rl/ds/rl-ds-fn-probe"}


@pytest.mark.parametrize("test, reason", [
    (one_write("lambda", "delete_function", {"FunctionName": "rl-ds-model"}), "not exactly"),
    (one_write("lambda", "invoke", {"FunctionName": "rl-ds-probe-*"}), "not exactly"),
    (one_write("cloudwatch", "delete_alarms", {"AlarmNames": ["rl-ds-probe-alarm", "rl-ds-model-errors"]}), "not exactly"),
    (one_write("iam", "create_role", {"RoleName": "rl-ds-probe-x"}), "neither a read"),
    (one_write("bedrock-runtime", "converse", {"modelId": "amazon.nova-lite-v1:0"}), "neither a read"),
    (one_write("sts", "get_session_token", {}), "could return a secret"),
    (one_write("dynamodb", "put_item", {"TableName": "rl-ds-locks", "Item": {"lock_id": {"S": "bedrock-queue"}}}), "only the item"),
    (one_write("s3", "put_object", {"Bucket": "rl-ds-registry-${account_id}-eu-north-1", "Key": "models/x"}), "only rl-ds-probe"),
    (one_write("s3", "delete_bucket", {"Bucket": "rl-ds-registry-${account_id}-eu-north-1"}), "only rl-ds-probe"),
    (one_write("s3", "get_object", {"Bucket": "rl-ds-holdout-${account_id}-eu-north-1", "Key": "x"}), "holdout"),
    (one_write("lambda", "create_function", FUNCTION | {"Role": "arn:aws:iam::${account_id}:role/rl/ds/rl-ds-fn-model"}), "ARN"),
    (one_write("lambda", "create_function", FUNCTION), "without delete_function"),
    (one_write("s3", "put_object", {"Bucket": BUCKET, "Key": "a"}), "without delete_all_versions"),
    (one_write("ec2", "describe_vpcs", {"VpcIds": [ACCOUNT]}), "12-digit"),
    (changed(LOCK, writes=False), "not marked writes"),
    (changed(LOCK, wave=1), "wave 1 only reads"),
    (changed(LOCK, cleanup=[]), "without delete_item"),
    (changed(LOCK, go=None), "go means"),
    (changed(READ, colour="red"), "unknown keys"),
])
def test_wrong_request_is_refused(tmp_path, test, reason):
    write(tmp_path, 17, [test])
    with pytest.raises(probe.ProbeError, match=reason):
        probe.load(tmp_path)
    assert probe.main(ALLOWED, root=tmp_path, clients=lambda: pytest.fail("no client may be made")) == 2


def test_function_with_its_cleanup_is_accepted(tmp_path):
    write(tmp_path, 17, [changed(
        one_write("lambda", "create_function", FUNCTION), cleanup=[
            {"service": "lambda", "operation": "delete_function", "parameters": {"FunctionName": "rl-ds-probe-lambda"}},
            {"service": "logs", "operation": "delete_log_group",
             "parameters": {"logGroupName": "/aws/lambda/rl-ds-probe-lambda"}}])])
    assert len(probe.load(tmp_path)) == 1


OPERATOR = "arn:aws:iam::${account_id}:role/rl/ds/rl-ds-operator"


def bucket_policy(role=OPERATOR, test="ArnNotEquals", key="aws:PrincipalArn", principal="*", effect="Deny"):
    return {"service": "s3", "operation": "put_bucket_policy", "parameters": {"Bucket": BUCKET, "Policy": {
        "Version": "2012-10-17",
        "Statement": [{"Effect": effect, "Principal": principal, "Action": "s3:GetObject",
                       "Resource": f"arn:aws:s3:::{BUCKET}/*", "Condition": {test: {key: role}}}]}}}


def test_operator_may_be_the_one_reader_of_a_bucket_policy():
    step = bucket_policy()
    assert list(probe.check_step(step)) == []
    assert step == bucket_policy()  # the check does not change what is sent


@pytest.mark.parametrize("step", [
    bucket_policy(role=OPERATOR.replace("operator", "ci-apply")),
    bucket_policy(role=OPERATOR + "*"),
    bucket_policy(role=[OPERATOR]),
    bucket_policy(test="ArnEquals"),
    bucket_policy(key="aws:SourceArn"),
    bucket_policy(principal={"AWS": OPERATOR}),
    bucket_policy(effect="Allow"),
    {"service": "lambda", "operation": "create_function", "parameters": FUNCTION | {"Role": OPERATOR}},
])
def test_operator_role_is_refused_everywhere_else(step):
    assert any("names an ARN" in problem for problem in probe.check_step(step))


@pytest.mark.parametrize("operation", ["create_role", "update_role", "put_role_policy", "delete_role"])
def test_probe_cannot_change_the_operator_role(operation):
    step = {"service": "iam", "operation": operation, "parameters": {"RoleName": "rl-ds-operator"}}
    assert any("neither a read" in problem for problem in probe.check_step(step))


# Running

def test_wave_1_saves_only_what_the_file_asks_for(tmp_path):
    write(tmp_path, 16, [READ, LOCK])
    code, calls, saved = run(tmp_path, ["--wave", "1", "--run"], describe_vpcs={"Vpcs": [{"VpcId": "vpc-1"}]})
    assert (code, calls) == (0, [("ec2", "describe_vpcs")])
    assert saved["results"][0]["steps"][0]["answer"] == {"count": 1}
    assert "vpc-1" not in json.dumps(saved)


def test_run_needs_a_wave(tmp_path):
    write(tmp_path, 16, [READ])
    assert probe.main(["--run"], root=tmp_path, clients=lambda: pytest.fail("no client may be made")) == 2


@pytest.mark.parametrize("flags", [[], ["--allow-writes"], ["--allow-costs"]])
def test_writes_and_costs_need_both_flags(tmp_path, flags):
    write(tmp_path, 16, [LOCK])
    code, calls, saved = run(tmp_path, ["--wave", "2", "--run", *flags])
    assert (code, calls) == (0, [])
    assert saved["results"][0]["result"] == "not run"


def test_expected_refusal_is_go_and_the_item_is_deleted(tmp_path):
    write(tmp_path, 16, [LOCK])
    code, calls, saved = run(tmp_path, ALLOWED, put_item=[{}, AwsError("ConditionalCheckFailedException")])
    assert code == 0 and saved["results"][0]["result"] == "go"
    assert [c[1] for c in calls] == ["put_item", "put_item", "delete_item"]


def test_second_write_that_succeeds_is_no_go(tmp_path):
    write(tmp_path, 16, [LOCK])
    code, calls, saved = run(tmp_path, ALLOWED)
    assert code == 0 and saved["results"][0]["result"] == "no-go"
    assert calls[-1][1] == "delete_item"


@pytest.mark.parametrize("error, result", [("AccessDeniedException", "no-go"), ("ValidationException", "error")])
def test_cleanup_runs_after_an_error(tmp_path, error, result):
    write(tmp_path, 16, [LOCK])
    code, calls, saved = run(tmp_path, ALLOWED, put_item=[{}, AwsError(error)])
    assert saved["results"][0]["result"] == result and code == (result == "error")
    assert [c[1] for c in calls] == ["put_item", "put_item", "delete_item"]


def test_item_of_somebody_else_is_not_deleted(tmp_path):
    write(tmp_path, 16, [LOCK])
    code, calls, _ = run(tmp_path, ALLOWED, put_item=AwsError("ConditionalCheckFailedException"))
    assert code == 1 and [c[1] for c in calls] == ["put_item"]


def test_write_without_an_answer_is_cleaned_up(tmp_path):
    write(tmp_path, 16, [LOCK])
    _, calls, _ = run(tmp_path, ALLOWED, put_item=TimeoutError("read timed out"))
    assert [c[1] for c in calls] == ["put_item", "delete_item"]


# A function from a built zip in S3, as Brief 19 needs it

REGISTRY = "rl-ds-registry-${account_id}-eu-north-1"
OBJECT = {"Bucket": REGISTRY, "Key": "probe/19-monitor/probe.zip"}
NAME = {"FunctionName": "rl-ds-probe-lambda"}
PACKAGE = {
    "id": "package", "wave": 2, "writes": True, "costs": True, "go": "Both calls answer.",
    "steps": [
        {"service": "s3", "operation": "put_object", "parameters": OBJECT | {"Body": {"file": "build/probe.zip"}}},
        {"service": "lambda", "operation": "create_function",
         "parameters": FUNCTION | {"Code": {"S3Bucket": REGISTRY, "S3Key": OBJECT["Key"]}}},
        {"service": "lambda", "operation": "invoke", "parameters": NAME, "repeat": 2}],
    "cleanup": [
        {"service": "lambda", "operation": "delete_function", "parameters": NAME},
        {"service": "logs", "operation": "delete_log_group",
         "parameters": {"logGroupName": "/aws/lambda/rl-ds-probe-lambda"}},
        {"service": "s3", "operation": "delete_all_versions", "parameters": OBJECT}],
}
TAIL = base64.b64encode(b"private text\nREPORT RequestId: x\tDuration: 812.40 ms\tBilled Duration: 813 ms\t"
                        b"Memory Size: 1024 MB\tMax Memory Used: 310 MB\tInit Duration: 2100.5 ms\t\n").decode()
VERSION = {"Versions": [{"Key": OBJECT["Key"], "VersionId": "v1"}]}


def package(tmp_path, built=True, argv=ALLOWED, **answers):
    write(tmp_path, 19, [PACKAGE])
    if built:
        (tmp_path / "build").mkdir()
        (tmp_path / "build/probe.zip").write_bytes(b"zip")
    answers = {"get_function_configuration": AwsError("ResourceNotFoundException"),
               "list_object_versions": [{}, VERSION], "invoke": {"StatusCode": 200, "LogResult": TAIL}} | answers
    code, calls, saved = run(tmp_path, argv, **answers)
    return code, [c[1] for c in calls], saved


def test_package_goes_through_s3_and_everything_is_deleted(tmp_path):
    code, calls, saved = package(tmp_path)
    assert code == 0 and saved["results"][0]["result"] == "go"
    assert calls == ["list_object_versions", "get_function_configuration", "put_object", "create_function", "invoke",
                     "invoke", "delete_function", "delete_log_group", "list_object_versions", "delete_object"]


def test_run_time_and_memory_of_each_call_are_saved(tmp_path):
    saved = package(tmp_path)[2]
    numbers = saved["results"][0]["steps"][2]["invocations"]
    assert numbers == [{"duration_ms": 812.4, "billed_duration_ms": 813.0, "max_memory_used_mb": 310.0,
                        "init_duration_ms": 2100.5}] * 2
    assert "private text" not in json.dumps(saved)


def test_function_error_is_no_go_and_keeps_the_numbers(tmp_path):
    _, calls, saved = package(tmp_path, invoke={"StatusCode": 200, "FunctionError": "Unhandled", "LogResult": TAIL})
    result = saved["results"][0]
    assert result["result"] == "no-go" and result["steps"][2]["invocations"][0]["max_memory_used_mb"] == 310.0
    assert calls.count("invoke") == 1 and "delete_function" in calls


def test_missing_package_sends_nothing(tmp_path):
    code, calls, saved = package(tmp_path, built=False)
    assert (code, calls) == (0, [])
    assert saved["results"][0]["reason"] == "build first, not there: build/probe.zip"


@pytest.mark.parametrize("flags", [[], ["--allow-writes"]])
def test_package_is_not_sent_without_the_flags(tmp_path, flags):
    assert package(tmp_path, argv=["--wave", "2", "--run", *flags])[1] == []


@pytest.mark.parametrize("answers", [
    {"get_function_configuration": {}},
    {"list_object_versions": VERSION},
    {"get_function_configuration": AwsError("AccessDeniedException")},
])
def test_resource_that_was_there_before_is_not_touched(tmp_path, answers):
    code, calls, saved = package(tmp_path, **answers)
    assert code == 1 and saved["results"][0]["result"] == "error" and saved["results"][0]["reason"]
    assert not {"put_object", "create_function", "delete_function", "delete_object"} & set(calls)


def test_only_what_this_run_created_is_deleted(tmp_path):
    _, calls, _ = package(tmp_path, create_function=AwsError("AccessDeniedException"))
    assert "delete_function" not in calls and "delete_log_group" not in calls and "delete_object" in calls


def test_change_of_a_thing_the_test_did_not_create_is_refused(tmp_path):
    write(tmp_path, 19, [changed(PACKAGE, steps=PACKAGE["steps"][2:])])
    with pytest.raises(probe.ProbeError, match="did not create"):
        probe.load(tmp_path)


@pytest.mark.parametrize("key", ["probe/../models/x", "probe/", "models/x", "probe//x"])
def test_key_outside_probe_is_refused(tmp_path, key):
    write(tmp_path, 19, [one_write("s3", "put_object", {"Bucket": REGISTRY, "Key": key})])
    with pytest.raises(probe.ProbeError, match="only rl-ds-probe"):
        probe.load(tmp_path)


def test_cleanup_and_result_file_after_ctrl_c(tmp_path):
    write(tmp_path, 16, [LOCK])
    log = []
    with pytest.raises(KeyboardInterrupt):
        probe.main(ALLOWED, root=tmp_path, now=NOW, sleep=lambda s: None,
                   clients=lambda: lambda s: Client(s, log, {"put_item": KeyboardInterrupt()}))
    assert log[-1][1] == "delete_item"
    assert list((tmp_path / "brief-16/handover/probe").glob("*.json"))


def test_leftover_is_reported(tmp_path):
    write(tmp_path, 16, [LOCK])
    code, _, saved = run(tmp_path, ALLOWED, put_item=[{}, AwsError("ConditionalCheckFailedException")],
                         delete_item=AwsError("AccessDeniedException"))
    assert code == 1
    assert saved["results"][0]["leftovers"] == ["dynamodb delete_item: AccessDeniedException"]


def test_thing_that_never_existed_is_no_leftover(tmp_path):
    write(tmp_path, 16, [LOCK])
    code, _, saved = run(tmp_path, ALLOWED, put_item=TimeoutError("x"),
                         delete_item=AwsError("ResourceNotFoundException"))
    assert code == 1 and saved["results"][0]["leftovers"] == []


def test_saved_error_is_masked(tmp_path):
    write(tmp_path, 16, [READ])
    message = f"User: arn:aws:iam::{ACCOUNT}:user/someone may not do this in {ACCOUNT}"
    _, _, saved = run(tmp_path, ["--wave", "1", "--run"], describe_vpcs=AwsError("AccessDenied", message))
    text = json.dumps(saved)
    assert ACCOUNT not in text and "someone" not in text
    assert saved["results"][0]["result"] == "no-go"


def test_default_quota_when_none_is_applied(tmp_path):
    write(tmp_path, 16, [{
        "id": "quota", "wave": 1, "service": "service-quotas", "operation": "get_service_quota", "go": "An answer.",
        "fallback": "get_aws_default_service_quota", "parameters": {"ServiceCode": "sagemaker", "QuotaCode": "L-1"},
        "record": {"values": ["Quota.Value"]}}])
    _, calls, saved = run(tmp_path, ["--wave", "1", "--run"], get_service_quota=AwsError("NoSuchResourceException"),
                          get_aws_default_service_quota={"Quota": {"Value": 0.0}})
    assert [c[1] for c in calls] == ["get_service_quota", "get_aws_default_service_quota"]
    assert saved["results"][0]["steps"][0]["answer"] == {"Quota.Value": 0.0}


def test_pages_are_joined(tmp_path):
    write(tmp_path, 16, [changed(READ, record={"count": "Vpcs"})])
    pages = [{"Vpcs": [1, 2], "NextToken": "t"}, {"Vpcs": [3]}]
    _, calls, saved = run(tmp_path, ["--wave", "1", "--run"], describe_vpcs=pages)
    assert len(calls) == 2 and saved["results"][0]["steps"][0]["answer"] == {"count": 3}


def test_should_test_runs_only_when_named(tmp_path):
    write(tmp_path, 16, [changed(READ, should=True)])
    assert run(tmp_path, ["--wave", "1", "--run"])[1] == []
    assert len(run(tmp_path, ["--wave", "1", "--run", "--test", "vpcs"])[1]) == 1


def test_all_versions_of_a_key_are_deleted():
    log = []
    listed = {"Versions": [{"Key": "probe/a", "VersionId": "1"}, {"Key": "probe/a", "VersionId": "2"},
                           {"Key": "probe/ab", "VersionId": "3"}],
              "DeleteMarkers": [{"Key": "probe/a", "VersionId": "4"}]}
    client = Client("s3", log, {"list_object_versions": listed})
    assert probe.Runner._delete_all_versions(client, {"Bucket": "b", "Key": "probe/a"}) == {"deleted": 3}
    assert [c[2]["VersionId"] for c in log if c[1] == "delete_object"] == ["1", "2", "4"]


def test_values_of_earlier_steps_and_zip(tmp_path):
    (tmp_path / "h.py").write_text("def handler(event, context):\n    return 1\n")
    values = {"account_id": "A", "region": "R"}
    node = {"V": {"from": "v1", "path": "a.b"}, "N": "x-${account_id}-${region}", "Z": {"zip_of": ["h.py"]}}
    filled = probe.fill(node, values, {"v1": {"a": {"b": 7}}}, tmp_path)
    assert filled["V"] == 7 and filled["N"] == "x-A-R"
    assert filled["Z"] == probe.zip_bytes(["h.py"], tmp_path)
    with pytest.raises(probe.ProbeError):
        probe.zip_bytes(["../secret"], tmp_path)
