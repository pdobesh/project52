"""AWS adapters. boto3 is imported only when an adapter is built; tests use fakes.

Every module of the release path takes these objects as arguments:
    lambda_: invoke, get_alias, update_alias, update_code, publish_version, code_sha256
    registry: get(sort_key), put_alias(item, expected_revision)
    alarms: state(name), alarm_times(name, since)
    store: put(bucket, key, data, if_none_match), get(bucket, key)
"""
import base64
import json

from .common import ALIAS_KEY, MODEL_ID, Conflict, Exists, InvokeError

SORT_KEY = "item_id"  # brief-16/infra/16-base/tables.tf


def _client(service):
    import boto3  # lazy: offline checks never need it

    return boto3.client(service, region_name="eu-north-1")


def _code(error):
    return getattr(error, "response", {}).get("Error", {}).get("Code", "")


class Lambda:
    def __init__(self, client=None):
        self.client = client or _client("lambda")

    def invoke(self, function, qualifier, payload):
        response = self.client.invoke(FunctionName=function, Qualifier=qualifier,
                                      Payload=json.dumps(payload).encode())
        body = response["Payload"].read()
        if response.get("FunctionError"):
            raise InvokeError(response["FunctionError"])
        return json.loads(body)

    def get_alias(self, function, name):
        alias = self.client.get_alias(FunctionName=function, Name=name)
        routing = alias.get("RoutingConfig") or {}
        return {"function_version": alias["FunctionVersion"],
                "weights": routing.get("AdditionalVersionWeights") or {},
                "revision_id": alias["RevisionId"]}

    def update_alias(self, function, name, version, weights, revision_id=None):
        args = {"FunctionName": function, "Name": name, "FunctionVersion": version,
                "RoutingConfig": {"AdditionalVersionWeights": weights}}
        if revision_id:
            args["RevisionId"] = revision_id
        try:
            return self.client.update_alias(**args)["RevisionId"]
        except Exception as error:
            if _code(error) in ("PreconditionFailedException", "ResourceConflictException"):
                raise Conflict(_code(error)) from error
            raise

    def update_code(self, function, data):
        self.client.update_function_code(FunctionName=function, ZipFile=data)
        self.client.get_waiter("function_updated").wait(FunctionName=function)

    def publish_version(self, function):
        version = self.client.publish_version(FunctionName=function)["Version"]
        self.client.get_waiter("published_version_active").wait(
            FunctionName=function, Qualifier=version)
        return version

    def code_sha256(self, function, version):
        config = self.client.get_function_configuration(FunctionName=function, Qualifier=version)
        return base64.b64decode(config["CodeSha256"]).hex()


class Registry:
    def __init__(self, table=None):
        if table is None:
            import boto3

            table = boto3.resource("dynamodb", region_name="eu-north-1").Table("rl-ds-registry")
        self.table = table

    def get(self, sort_key):
        item = self.table.get_item(Key={"model_id": MODEL_ID, SORT_KEY: sort_key},
                                   ConsistentRead=True).get("Item")
        if item is None:
            return None
        item.pop(SORT_KEY, None)
        if "revision" in item:
            item["revision"] = int(item["revision"])
        return item

    def put_alias(self, item, expected_revision):
        args = {"Item": dict(item, **{SORT_KEY: ALIAS_KEY})}
        if expected_revision is None:
            args["ConditionExpression"] = "attribute_not_exists(model_id)"
        else:
            args["ConditionExpression"] = "#r = :r"
            args["ExpressionAttributeNames"] = {"#r": "revision"}
            args["ExpressionAttributeValues"] = {":r": expected_revision}
        try:
            self.table.put_item(**args)
        except Exception as error:
            if _code(error) == "ConditionalCheckFailedException":
                raise Conflict("registry revision") from error
            raise


class Alarms:
    def __init__(self, client=None):
        self.client = client or _client("cloudwatch")

    def state(self, name):
        found = self.client.describe_alarms(AlarmNames=[name])["MetricAlarms"]
        return found[0]["StateValue"] if found else "MISSING"

    def alarm_times(self, name, since):
        pages = self.client.get_paginator("describe_alarm_history").paginate(
            AlarmName=name, HistoryItemType="StateUpdate", StartDate=since)
        times = []
        for page in pages:
            for entry in page["AlarmHistoryItems"]:
                new = json.loads(entry["HistoryData"]).get("newState", {})
                if new.get("stateValue") == "ALARM":
                    times.append(entry["Timestamp"])
        return sorted(times)


class Store:
    def __init__(self, client=None):
        self.client = client or _client("s3")

    def put(self, bucket, key, data, if_none_match=True):
        args = {"Bucket": bucket, "Key": key, "Body": data}
        if if_none_match:
            args["IfNoneMatch"] = "*"
        try:
            self.client.put_object(**args)
        except Exception as error:
            if _code(error) in ("PreconditionFailed", "412"):
                raise Exists(key) from error
            raise

    def get(self, bucket, key):
        return self.client.get_object(Bucket=bucket, Key=key)["Body"].read()
