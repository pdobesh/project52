"""The AWS adapters against the real service models (botocore Stubber): no network, static fake keys.

Needs boto3, so it is not part of the offline check. Run from brief-17/: python -m pytest boto3_tests
"""
import datetime as dt
import io
import json
import re
from decimal import Decimal

import pytest

boto3 = pytest.importorskip("boto3")  # not part of the offline check's environment

from botocore.response import StreamingBody  # noqa: E402
from botocore.stub import ANY, Stubber  # noqa: E402

from b17_data.canonical import dumps, sha256_hex  # noqa: E402
from b17_release import clients, verify  # noqa: E402
from b17_release.common import ALIAS_KEY, MODEL_ID, Conflict, Exists, InvokeError  # noqa: E402
from b17_train import publish  # noqa: E402

FAKE = {"region_name": "eu-north-1", "aws_access_key_id": "test", "aws_secret_access_key": "test",
        "aws_session_token": "test"}
FN = "rl-ds-model"
CODE = "function code"


@pytest.fixture
def stubbed():
    stubs = []

    def make(service, client=None):
        client = client or boto3.client(service, **FAKE)
        stub = Stubber(client)
        stub.activate()
        stubs.append(stub)
        return client, stub

    yield make
    for stub in stubs:
        stub.assert_no_pending_responses()


def body(data):
    return StreamingBody(io.BytesIO(data), len(data))


def test_invoke(stubbed):
    client, stub = stubbed("lambda")
    sent = {"FunctionName": FN, "Qualifier": "live", "Payload": b'{"a": 1}'}
    stub.add_response("invoke", {"StatusCode": 200, "Payload": body(b'{"b": 2}')}, sent)
    stub.add_response("invoke", {"StatusCode": 200, "FunctionError": "Unhandled",
                                 "Payload": body(b"{}")}, sent)
    adapter = clients.Lambda(client)
    assert adapter.invoke(FN, "live", {"a": 1}) == {"b": 2}
    with pytest.raises(InvokeError):
        adapter.invoke(FN, "live", {"a": 1})


def test_alias(stubbed):
    client, stub = stubbed("lambda")
    name = {"FunctionName": FN, "Name": "live"}
    stub.add_response("get_alias", {"FunctionVersion": "1", "RevisionId": "r1"}, name)
    stub.add_response("get_alias", {"FunctionVersion": "1", "RevisionId": "r2",
                                    "RoutingConfig": {"AdditionalVersionWeights": {"2": 0.1}}}, name)
    sent = dict(name, FunctionVersion="1", RoutingConfig={"AdditionalVersionWeights": {"2": 0.1}})
    stub.add_response("update_alias", {"RevisionId": "r3"}, dict(sent, RevisionId="r2"))
    stub.add_response("update_alias", {"RevisionId": "r4"}, sent)
    adapter = clients.Lambda(client)
    assert adapter.get_alias(FN, "live") == {"function_version": "1", "weights": {}, "revision_id": "r1"}
    assert adapter.get_alias(FN, "live")["weights"] == {"2": 0.1}
    assert adapter.update_alias(FN, "live", "1", {"2": 0.1}, "r2") == "r3"
    assert adapter.update_alias(FN, "live", "1", {"2": 0.1}) == "r4"


@pytest.mark.parametrize("code, status", [("PreconditionFailedException", 412),
                                          ("ResourceConflictException", 409)])
def test_alias_conflict(stubbed, code, status):
    client, stub = stubbed("lambda")
    stub.add_client_error("update_alias", code, http_status_code=status)
    with pytest.raises(Conflict):
        clients.Lambda(client).update_alias(FN, "live", "1", {}, "old")


def test_code_publish_and_hash(stubbed):
    client, stub = stubbed("lambda")
    stub.add_response("update_function_code", {}, {"FunctionName": FN, "ZipFile": b"zip"})
    stub.add_response("get_function_configuration", {"LastUpdateStatus": "Successful"},
                      {"FunctionName": FN})
    stub.add_response("publish_version", {"Version": "7"}, {"FunctionName": FN})
    version = {"FunctionName": FN, "Qualifier": "7"}
    stub.add_response("get_function_configuration", {"State": "Active"}, version)
    encoded = "q80="  # base64 of ab cd
    stub.add_response("get_function_configuration", {"CodeSha256": encoded}, version)
    adapter = clients.Lambda(client)
    adapter.update_code(FN, b"zip")
    assert adapter.publish_version(FN) == "7"
    assert adapter.code_sha256(FN, "7") == "abcd"


def table(stubbed):
    resource = boto3.resource("dynamodb", **FAKE)
    _, stub = stubbed("dynamodb", resource.meta.client)
    return clients.Registry(resource.Table("rl-ds-registry")), stub


def test_registry_get(stubbed):
    registry, stub = table(stubbed)
    sent = {"TableName": "rl-ds-registry", "ConsistentRead": True,
            "Key": {"model_id": MODEL_ID, "item_id": ALIAS_KEY}}
    stub.add_response("get_item", {"Item": {
        "model_id": {"S": MODEL_ID}, "item_id": {"S": ALIAS_KEY}, "revision": {"N": "3"},
        "alarm_at": {"NULL": True}}}, sent)
    stub.add_response("get_item", {}, sent)
    item = registry.get(ALIAS_KEY)
    assert item == {"model_id": MODEL_ID, "revision": 3, "alarm_at": None}
    assert not isinstance(item["revision"], Decimal)
    assert registry.get(ALIAS_KEY) is None


def names_are_safe(args):
    """Only placeholders and the partition key appear as names: no reserved word can slip in."""
    text = re.sub(r"[#:]\w+|attribute_not_exists|\bSET\b", " ", args["ConditionExpression"])
    return set(re.findall(r"[A-Za-z_]\w*", text)) <= {"model_id"}


@pytest.mark.parametrize("expected", [None, 2])
def test_registry_put(stubbed, expected):
    registry, stub = table(stubbed)
    seen = []
    registry.table.meta.client.meta.events.register(
        "provide-client-params.dynamodb.PutItem", lambda params, **_: seen.append(dict(params)))
    stub.add_response("put_item", {}, None)
    stub.add_client_error("put_item", "ConditionalCheckFailedException", http_status_code=400)
    item = {"model_id": MODEL_ID, "revision": 3, "state": "live", "version": "1", "alarm_at": None}
    registry.put_alias(item, expected)
    with pytest.raises(Conflict):
        registry.put_alias(item, expected)
    assert all(names_are_safe(args) for args in seen) and len(seen) == 2
    assert ("ExpressionAttributeValues" in seen[0]) == (expected is not None)
    assert "item_id" not in item


def test_alarms(stubbed):
    client, stub = stubbed("cloudwatch")
    stub.add_response("describe_alarms", {"MetricAlarms": [{"StateValue": "OK"}]},
                      {"AlarmNames": ["a"]})
    stub.add_response("describe_alarms", {"MetricAlarms": []}, {"AlarmNames": ["a"]})
    since = dt.datetime(2026, 1, 1, tzinfo=dt.timezone.utc)
    sent = {"AlarmName": "a", "HistoryItemType": "StateUpdate", "StartDate": since}

    def entry(minute, state):
        return {"Timestamp": since + dt.timedelta(minutes=minute),
                "HistoryData": json.dumps({"newState": {"stateValue": state}})}

    stub.add_response("describe_alarm_history",
                      {"AlarmHistoryItems": [entry(3, "ALARM"), entry(2, "OK")], "NextToken": "n"}, sent)
    stub.add_response("describe_alarm_history", {"AlarmHistoryItems": [entry(1, "ALARM")]},
                      dict(sent, NextToken="n"))
    adapter = clients.Alarms(client)
    assert adapter.state("a") == "OK"
    assert adapter.state("a") == "MISSING"
    assert adapter.alarm_times("a", since) == [since + dt.timedelta(minutes=m) for m in (1, 3)]


def test_store(stubbed):
    client, stub = stubbed("s3")
    put = {"Bucket": "b", "Key": "k", "Body": b"x"}
    stub.add_response("put_object", {}, dict(put, IfNoneMatch="*"))
    stub.add_response("put_object", {}, put)
    stub.add_client_error("put_object", "PreconditionFailed", http_status_code=412)
    stub.add_response("get_object", {"Body": body(b"x")}, {"Bucket": "b", "Key": "k"})
    store = clients.Store(client)
    store.put("b", "k", b"x")
    store.put("b", "k", b"x", if_none_match=False)
    with pytest.raises(Exists):
        store.put("b", "k", b"x")
    assert store.get("b", "k") == b"x"


@pytest.mark.parametrize("stored_before", [False, True])
def test_publish(stubbed, tmp_path, stored_before):
    s3, s3_stub = stubbed("s3")
    ddb, ddb_stub = stubbed("dynamodb")
    model, oof, bundle = b"model", b"oof", b"bundle"
    oof_name = f"oof-{sha256_hex(oof)}.ndjson"
    manifest = {"model_id": MODEL_ID, "artefact_sha256": sha256_hex(model), "canonical_sha256": "c",
                "snapshot_id": "s1", "git_commit": "g", "created_at": "2026-01-01T00:00:00Z",
                "attestation_sha256": sha256_hex(bundle), "files": [{"path": oof_name}]}
    data = (dumps(manifest) + "\n").encode()
    for name, content in (("model.onnx", model), ("oof.ndjson", oof), ("manifest.json", data),
                          ("m.jsonl", bundle)):
        (tmp_path / name).write_bytes(content)
    for _ in range(4):
        s3_stub.add_response("put_object", {}, {"Bucket": "b", "Key": ANY, "Body": ANY,
                                                "IfNoneMatch": "*"})
    key = f"models/{MODEL_ID}/{sha256_hex(model)}/manifest.json"
    if stored_before:
        s3_stub.add_client_error("put_object", "PreconditionFailed", http_status_code=412)
        s3_stub.add_response("get_object", {"Body": body(data)}, {"Bucket": "b", "Key": key})
        ddb_stub.add_client_error("put_item", "ConditionalCheckFailedException", http_status_code=400)
    else:
        s3_stub.add_response("put_object", {}, {"Bucket": "b", "Key": key, "Body": data,
                                                "IfNoneMatch": "*"})
        ddb_stub.add_response("put_item", {}, {
            "TableName": "t", "Item": ANY, "ConditionExpression": "attribute_not_exists(model_id)"})
    item = publish.publish_model(tmp_path, tmp_path / "m.jsonl", tmp_path / "m.jsonl", s3, ddb, "b", "t")
    assert item["manifest_key"] == key and item["status"] == "candidate"


def gh(tmp_path, stderr, code=1):
    class Done:
        returncode = code

    Done.stderr = stderr
    return verify.gh_verify(tmp_path / "f", "o/r", runner=lambda command, **_: Done)


@pytest.mark.parametrize("stderr", [
    "Error: no attestations found",
    'Error: verifying with issuer "sigstore.dev": failed to verify signature',
    "Error: expected SourceRepositoryRef to be refs/heads/main, got refs/heads/x"])
def test_gh_refusal(tmp_path, stderr):
    assert gh(tmp_path, stderr) is False


@pytest.mark.parametrize("stderr, code", [
    ('Get "https://api.github.com/x": dial tcp: lookup api.github.com: no such host', 1),
    ("error connecting to api.github.com", 1),
    ("HTTP 502: Bad Gateway", 1),
    ('verifying with issuer "sigstore.dev": failed to create TUF client', 1),
    ("unknown flag: --source-ref", 1),
    ("", 1),
    ("no attestations found", 4)])
def test_gh_tool_error_is_not_a_refusal(tmp_path, stderr, code):
    with pytest.raises(verify.ToolError):
        gh(tmp_path, stderr, code)
