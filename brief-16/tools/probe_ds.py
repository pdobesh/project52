"""The one probe of Briefs 16 to 20. Only the owner runs it, with --run; the runbook is docs/runbook-probe.md.

Without --run it reads brief-NN/probe.yaml of every brief, checks every request and prints what would be sent:
no AWS call and no boto3. A test that several briefs name runs once. The file format is described in
brief-16/probe.yaml.

Safety: reads are recognised by the name of the operation; every other operation has to be on the list WRITES,
and each resource it names has to be an exact rl-ds-probe-* name (or the probe item and probe/ keys of
ds-interfaces-v1.md, section 3). A test changes only what it created itself: when a resource of that name is
already there, the test does not start. What it created it deletes, also after an error or Ctrl+C.
"""

from __future__ import annotations

import argparse
import base64
import copy
import io
import json
import re
import sys
import time
import zipfile
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
BRIEFS = (16, 17, 18, 19, 20)
REGION = "eu-north-1"
WAVES = (1, 2)

PROBE_NAME = re.compile(r"rl-ds-probe-[a-z0-9]+(?:-[a-z0-9]+)*")
PROBE_LOGS = re.compile(r"/aws/lambda/rl-ds-probe-[a-z0-9]+(?:-[a-z0-9]+)*")
PROBE_BUCKET = re.compile(r"rl-ds-probe-[a-z0-9-]+-\$\{account_id\}-(?:eu-north-1|\$\{region\})")
REGISTRY_BUCKET = re.compile(r"rl-ds-registry-\$\{account_id\}-(?:eu-north-1|\$\{region\})")
PROBE_KEY = re.compile(r"probe(?:/[A-Za-z0-9_-][A-Za-z0-9._-]*)+")
PROBE_ARN = re.compile(
    r"arn:aws:[a-z0-9-]+:(?:eu-north-1|\$\{region\})?:(?:\$\{account_id\})?:"
    r"(?:(?:function|rule|alarm):?/?rl-ds-probe-[a-z0-9-]+|role/rl/ds/rl-ds-fn-(?:probe|monitor)"
    r"|rl-ds-probe-[a-z0-9-]+-\$\{account_id\}-(?:eu-north-1|\$\{region\})(?:/\*)?)")
# Only as the one reader that a bucket policy leaves out of its Deny, see _without_one_reader.
OPERATOR_ARN = "arn:aws:iam::${account_id}:role/rl/ds/rl-ds-operator"

READ = re.compile(r"(?:get|list|describe|head)_[a-z0-9_]+|filter_log_events")
SECRET = re.compile(r"token|credential|secret|password|authorization")
SECRET_SERVICES = {"sts", "sso", "secretsmanager", "ssm", "iam", "cognito-identity", "cognito-idp"}

# Parameter that holds the name, per allowed write operation.
WRITES = {
    "lambda": dict.fromkeys(
        ("create_function", "update_function_code", "update_function_configuration", "publish_version",
         "create_alias", "update_alias", "delete_alias", "invoke", "put_function_concurrency",
         "delete_function_concurrency", "add_permission", "remove_permission", "delete_function"), "FunctionName"),
    "cloudwatch": {"put_metric_alarm": "AlarmName", "set_alarm_state": "AlarmName", "delete_alarms": "AlarmNames",
                   "put_metric_data": "Namespace"},
    "events": {"put_rule": "Name", "put_targets": "Rule", "remove_targets": "Rule", "delete_rule": "Name"},
    "logs": {"delete_log_group": "logGroupName"},
    "dynamodb": {"put_item": "TableName", "delete_item": "TableName"},
    "s3": dict.fromkeys(("create_bucket", "put_public_access_block", "put_bucket_policy", "delete_bucket_policy",
                         "delete_bucket", "put_object", "delete_all_versions"), "Bucket"),
}
# What removes the result of a creating operation. A metric data point cannot be deleted; it expires.
CREATES = {("lambda", "create_function"), ("cloudwatch", "put_metric_alarm"), ("events", "put_rule"),
           ("dynamodb", "put_item"), ("s3", "create_bucket"), ("s3", "put_object")}
UNDO = {
    ("lambda", "create_function"): ("lambda", "delete_function"),
    ("cloudwatch", "put_metric_alarm"): ("cloudwatch", "delete_alarms"),
    ("events", "put_rule"): ("events", "delete_rule"),
    ("events", "put_targets"): ("events", "remove_targets"),
    ("dynamodb", "put_item"): ("dynamodb", "delete_item"),
    ("s3", "create_bucket"): ("s3", "delete_bucket"),
    ("s3", "put_object"): ("s3", "delete_all_versions"),
}
GONE = {"ResourceNotFoundException", "NoSuchBucket", "NoSuchKey", "NoSuchBucketPolicy", "NotFound", "404"}
REFUSED = {"AccessDenied", "AccessDeniedException", "UnauthorizedOperation", "AuthorizationError",
           "FunctionError", "OptInRequired", "SubscriptionRequiredException", "EndpointConnectionError", "UnknownServiceError"}

TEST_KEYS = {"id", "test", "title", "wave", "writes", "costs", "should", "go", "decides", "steps", "cleanup",
             "runs_in", "manual", "service", "operation", "parameters", "record", "fallback"}
STEP_KEYS = {"name", "service", "operation", "parameters", "expect", "record", "repeat", "retry", "fallback"}


class ProbeError(Exception):
    """The probe files are wrong. Nothing ran."""


# Reading and checking the files

def step_of(raw, where):
    unknown = set(raw) - STEP_KEYS
    if unknown:
        raise ProbeError(f"{where}: unknown keys {sorted(unknown)}")
    if not raw.get("service") or not raw.get("operation"):
        raise ProbeError(f"{where}: service and operation are required")
    step = {"parameters": {}, "expect": "ok", "repeat": 1, **raw}
    if (step["service"], step["operation"]) == ("lambda", "invoke"):
        # The log tail ends with the REPORT line: run time and largest memory use.
        step["parameters"] = {"LogType": "Tail", **step["parameters"]}
    return step


def test_of(raw, brief):
    where = f"{brief}: {raw.get('id', 'a test without id')}"
    unknown = set(raw) - TEST_KEYS
    if unknown or not raw.get("id"):
        raise ProbeError(f"{where}: unknown keys {sorted(unknown)}" if unknown else f"{where}: id is required")
    test = {
        "id": raw["id"], "key": raw.get("test"), "title": raw.get("title", raw["id"]), "briefs": [brief],
        "should": bool(raw.get("should")), "writes": raw.get("writes", False), "costs": raw.get("costs", False),
        "go": raw.get("go"), "decides": raw.get("decides"), "manual": raw.get("manual"),
        "runs_in": raw.get("runs_in"), "wave": raw.get("wave"), "steps": [], "cleanup": [],
    }
    if test["runs_in"]:
        if not test["key"] or "steps" in raw or "service" in raw:
            raise ProbeError(f"{where}: runs_in needs the key test and no calls")
        return test
    if not test["go"]:
        raise ProbeError(f"{where}: says nothing about what go means")
    if test["manual"]:
        return test
    if test["wave"] not in WAVES:
        raise ProbeError(f"{where}: wave must be 1 or 2, or the test needs the key manual")
    if "service" in raw:
        if "steps" in raw:
            raise ProbeError(f"{where}: either one call or steps")
        steps = [{k: raw[k] for k in ("service", "operation", "parameters", "record", "fallback") if k in raw}]
    else:
        steps = raw.get("steps") or []
    if not steps:
        raise ProbeError(f"{where}: no calls")
    test["steps"] = [step_of(s, f"{where}, step {i}") for i, s in enumerate(steps, 1)]
    test["cleanup"] = [step_of(s, f"{where}, cleanup {i}") for i, s in enumerate(raw.get("cleanup") or [], 1)]
    problems = check_test(test)
    if problems:
        raise ProbeError("; ".join(f"{where}: {p}" for p in problems))
    return test


def strings(node):
    if isinstance(node, str):
        yield node
    elif isinstance(node, dict):
        for value in node.values():
            yield from strings(value)
    elif isinstance(node, list):
        for value in node:
            yield from strings(value)


def _is_write(step):
    return step["operation"] in WRITES.get(step["service"], {})


def resources(step):
    """What a write touches, as (service, name, key), with the placeholders still in the names."""
    if not _is_write(step) or step["operation"] == "put_metric_data":
        return set()
    service, parameters = step["service"], step["parameters"]
    name = parameters.get(WRITES[service][step["operation"]])
    if service == "logs":  # a function makes its own log group, so the group belongs to the function
        return {("lambda", str(name).removeprefix("/aws/lambda/"), None)}
    names = name if isinstance(name, list) else [name]
    return {(service, n, parameters.get("Key") if service == "s3" else None) for n in names}


def files_of(node):
    """Paths of {file: path} and {zip_of: [paths]} in the parameters."""
    if isinstance(node, dict):
        if set(node) == {"file"}:
            yield node["file"]
        elif set(node) == {"zip_of"}:
            yield from node["zip_of"]
        else:
            for value in node.values():
                yield from files_of(value)
    elif isinstance(node, list):
        for value in node:
            yield from files_of(value)


def _without_one_reader(step):
    """The parameters without the operator role where a Deny of a bucket policy spares it. That gives it no right."""
    policy = step["parameters"].get("Policy")
    if (step["service"], step["operation"]) != ("s3", "put_bucket_policy") or not isinstance(policy, dict):
        return step["parameters"]
    parameters = copy.deepcopy(step["parameters"])
    for statement in parameters["Policy"].get("Statement", []):
        spared = statement.get("Condition", {}).get("ArnNotEquals", {})
        if statement.get("Effect") == "Deny" and spared.get("aws:PrincipalArn") == OPERATOR_ARN:
            del spared["aws:PrincipalArn"]
    return parameters


def check_step(step):
    """Problems of one request. The placeholders are still in the text, so a real account ID never matches."""
    service, operation, parameters = step["service"], step["operation"], step["parameters"]
    label = f"{service} {operation}"
    if any(re.search(r"(?<!\d)\d{12}(?!\d)", s) for s in strings(parameters)):
        yield f"{label}: holds a 12-digit number, use ${{account_id}}"
    if any("rl-ds-holdout" in s for s in strings(parameters)):
        yield f"{label}: touches the holdout"
    if not _is_write(step):
        if not READ.fullmatch(operation):
            yield f"{label}: neither a read nor on the list of writes"
        elif service in SECRET_SERVICES or SECRET.search(operation):
            yield f"{label}: could return a secret"
        elif service == "s3" and operation == "get_object":
            yield from _check_s3(label, parameters)
        return
    for text in strings(_without_one_reader(step)):
        if text.startswith("arn:") and not PROBE_ARN.fullmatch(text):
            yield f"{label}: names an ARN that is not a probe resource"
    name = parameters.get(WRITES[service][operation])
    if service == "dynamodb":
        key = parameters.get("Item") if operation == "put_item" else parameters.get("Key")
        if name != "rl-ds-locks" or (key or {}).get("lock_id") != {"S": "probe"}:
            yield f"{label}: only the item probe of rl-ds-locks"
        if operation == "put_item" and parameters.get("ConditionExpression") != "attribute_not_exists(lock_id)":
            yield f"{label}: needs the condition attribute_not_exists(lock_id), it must not overwrite"
    elif service == "s3":
        yield from _check_s3(label, parameters, bucket_call="Key" not in parameters)
    elif operation == "put_metric_data":
        metrics = [m.get("MetricName", "") for m in parameters.get("MetricData") or []]
        if name != "RL/DS" or not metrics or not all(PROBE_NAME.fullmatch(m) for m in metrics):
            yield f"{label}: only metrics rl-ds-probe-<name> in the namespace RL/DS"
    elif service == "logs":
        if not PROBE_LOGS.fullmatch(str(name)):
            yield f"{label}: not the log group of a probe function"
    else:
        names = name if isinstance(name, list) else [name]
        if not names or not all(isinstance(n, str) and PROBE_NAME.fullmatch(n) for n in names):
            yield f"{label}: the name is not exactly rl-ds-probe-<name>"
    if operation == "create_function" and not str(parameters.get("Role", "")).startswith("arn:"):
        yield f"{label}: the role has to be a full ARN"
    if operation == "add_permission" and parameters.get("Principal") != "events.amazonaws.com":
        yield f"{label}: only EventBridge may get a permission"
    if operation == "put_bucket_policy":
        policy = parameters.get("Policy")
        statements = policy.get("Statement", []) if isinstance(policy, dict) else None
        if statements is None or any(s.get("Effect") != "Deny" for s in statements):
            yield f"{label}: write the policy as YAML, with Deny statements only"


def _check_s3(label, parameters, bucket_call=False):
    bucket, key = str(parameters.get("Bucket", "")), str(parameters.get("Key", ""))
    if PROBE_BUCKET.fullmatch(bucket):
        return
    if bucket_call or not REGISTRY_BUCKET.fullmatch(bucket) or not PROBE_KEY.fullmatch(key):
        yield f"{label}: only rl-ds-probe-<name>-${{account_id}}-eu-north-1, or probe/<key> in rl-ds-registry"


def _target(step):
    name = step["parameters"].get(WRITES[step["service"]][step["operation"]])
    return (name[0] if isinstance(name, list) and name else name, step["parameters"].get("Key")
            if step["service"] == "s3" else None)


def check_test(test):
    problems = [p for step in test["steps"] + test["cleanup"] for p in check_step(step)]
    if problems:
        return problems
    writes = any(_is_write(s) for s in test["steps"] + test["cleanup"])
    if writes and test["writes"] is not True:
        problems.append("writes, but is not marked writes: true")
    if writes and test["wave"] == 1:
        problems.append("wave 1 only reads")
    if test["wave"] == 1 and test["costs"]:
        problems.append("wave 1 costs nothing")
    if any(s["service"] == "ce" for s in test["steps"]) and not test["costs"]:
        problems.append("Cost Explorer bills every request: mark it costs: true")
    created = set()
    for step in test["steps"] + test["cleanup"]:
        if (step["service"], step["operation"]) in CREATES and step in test["steps"]:
            created |= resources(step)
        elif resources(step) - created:
            problems.append(f"{step['operation']} changes something that the test did not create")
    done = {(s["service"], s["operation"], _target(s)) for s in test["cleanup"] if _is_write(s)}
    for step in test["steps"]:
        undo = UNDO.get((step["service"], step["operation"]))
        if undo and (*undo, _target(step)) not in done:
            problems.append(f"{step['operation']} without {undo[1]} of the same name in cleanup")
        if (step["service"], step["operation"]) == ("lambda", "create_function"):
            group = f"/aws/lambda/{step['parameters']['FunctionName']}"
            if ("logs", "delete_log_group", (group, None)) not in done:
                problems.append(f"the log group {group} is not deleted")
    return problems


def _identity(test):
    """Tests with the same identity run once: a shared test name, or the same single read."""
    if test["key"]:
        return test["key"]
    if test["wave"] == 1 and len(test["steps"]) == 1:
        step = test["steps"][0]
        return json.dumps([step["service"], step["operation"], step["parameters"]], sort_keys=True)
    return f"{test['briefs'][0]}/{test['id']}"


def load(root=ROOT):
    """All tests of all briefs, each once. A brief without probe.yaml has nothing to probe."""
    merged, references = {}, []
    for number in BRIEFS:
        brief = f"brief-{number}"
        path = Path(root) / brief / "probe.yaml"
        if not path.is_file():
            continue
        document = yaml.safe_load(path.read_text(encoding="utf-8"))
        if not isinstance(document, dict) or document.get("version") != 1 or document.get("brief") != brief:
            raise ProbeError(f"{brief}/probe.yaml: needs version: 1 and brief: {brief}")
        for raw in document.get("tests") or []:
            test = test_of(raw, brief)
            if test["runs_in"]:
                references.append(test)
                continue
            identity = _identity(test)
            if identity not in merged:
                merged[identity] = test
                continue
            first = merged[identity]
            if any(first[k] != test[k] for k in ("steps", "cleanup", "wave", "manual")) and test["key"]:
                raise ProbeError(f"{test['key']} is defined differently in {first['briefs'][0]} and {brief}: "
                                 f"one of them has to say runs_in")
            first["briefs"].append(brief)
    for test in references:
        if test["key"] in merged:
            merged[test["key"]]["briefs"].append(test["briefs"][0])
        elif (Path(root) / test["runs_in"] / "probe.yaml").is_file():
            raise ProbeError(f"{test['briefs'][0]}: {test['key']} is not in {test['runs_in']}/probe.yaml")
    tests = list(merged.values())
    ids = Counter(t["id"] for t in tests)
    if [i for i, n in ids.items() if n > 1]:
        raise ProbeError(f"the same id for two tests: {sorted(i for i, n in ids.items() if n > 1)}")
    return tests


# Requests

def zip_bytes(names, root):
    """Files of the repository as one zip with fixed times, so that the same files give the same zip."""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for name in names:
            path = repo_file(name, root)
            info = zipfile.ZipInfo(path.name, date_time=(2020, 1, 1, 0, 0, 0))
            info.external_attr = 0o644 << 16
            archive.writestr(info, path.read_bytes())
    return buffer.getvalue()


def repo_file(name, root):
    path = (Path(root) / name).resolve()
    if not path.is_relative_to(Path(root).resolve()):
        raise ProbeError(f"{name} is outside the repository")
    return path


def missing_files(test, root):
    names = {n for step in test["steps"] for n in files_of(step["parameters"])}
    return sorted(n for n in names if not repo_file(n, root).is_file())


def pick(node, path):
    for part in path.split("."):
        node = node.get(part) if isinstance(node, dict) else None
    return node


def fill(node, values, saved, root):
    """Replaces ${account_id}, ${region}, {from: step, path: a.b}, {file: path} and {zip_of: [paths]}."""
    if isinstance(node, str):
        return re.sub(r"\$\{(account_id|region)\}", lambda m: values[m[1]], node)
    if isinstance(node, list):
        return [fill(v, values, saved, root) for v in node]
    if isinstance(node, dict):
        if set(node) == {"from", "path"}:
            if node["from"] not in saved:
                raise LookupError(f"step {node['from']} has no answer")
            return pick(saved[node["from"]], node["path"])
        if set(node) == {"file"}:
            return repo_file(node["file"], root).read_bytes()
        if set(node) == {"zip_of"}:
            return zip_bytes(node["zip_of"], root)
        return {k: fill(v, values, saved, root) for k, v in node.items()}
    return node


def request(step, values, saved, root):
    parameters = fill(step["parameters"], values, saved, root)
    if step["operation"] == "put_bucket_policy":
        parameters["Policy"] = json.dumps(parameters["Policy"])
    return parameters


# Running

class FunctionError(Exception):
    """The function ran and failed. Its message could hold anything, so it is not repeated."""


REPORT = re.compile(r"(Init Duration|Billed Duration|Duration|Max Memory Used): ([\d.]+) (ms|MB)")


def invocation(answer):
    """Numbers of the REPORT line of one invocation, for example {"duration_ms": 812.4, "max_memory_used_mb": 310.0}."""
    text = base64.b64decode(answer.get("LogResult") or "").decode("utf-8", errors="replace")
    line = next((t for t in reversed(text.splitlines()) if t.startswith("REPORT ")), "")
    return {f"{name.lower().replace(' ', '_')}_{unit.lower()}": float(value) for name, value, unit in REPORT.findall(line)}


def was_refused(error):
    """AWS answered that it did not do it. After a timeout or a 5xx answer the resource may exist."""
    response = getattr(error, "response", None)
    if not isinstance(response, dict):
        return False
    return (response.get("ResponseMetadata") or {}).get("HTTPStatusCode", 400) < 500


def error_code(error):
    response = getattr(error, "response", None)
    if isinstance(response, dict):
        return str((response.get("Error") or {}).get("Code") or type(error).__name__)
    return type(error).__name__


def summarise(answer, rule):
    """Only what the file asks for. Without a rule: that an answer came, and nothing of its content."""
    if not rule:
        return "answered"
    if "values" in rule:
        return {path: pick(answer, path) for path in rule["values"]}
    if "count" in rule:
        items = pick(answer, rule["count"])
        return {"count": len(items)} if isinstance(items, list) else {"no list, keys": sorted(answer)}
    items = pick(answer, rule["list"])
    if not isinstance(items, list):
        return {"no list, keys": sorted(answer)}
    if "positive" in rule:
        items = [i for i in items if (i.get(rule["positive"]) or 0) > 0]
    if "contains" in rule:
        items = [i for i in items if rule["contains"].lower() in json.dumps(i, default=str).lower()]
    keep = rule["keep"]
    return {"count": len(items), "items": [{k: i.get(k) for k in keep} for i in items]}


class Runner:
    """Runs tests one after another. `client(service)` returns a boto3 client or a fake."""

    def __init__(self, client, account, root=ROOT, sleep=time.sleep):
        self.client, self.root, self.sleep = client, root, sleep
        self.values = {"account_id": account, "region": REGION}

    def _send(self, step, parameters):
        client = self.client(step["service"])
        if step["operation"] == "delete_all_versions":
            return self._delete_all_versions(client, parameters)
        method = getattr(client, step["operation"])
        answer = method(**parameters)
        record = step.get("record") or {}
        field = record.get("list") or record.get("count")
        token = next((k for k in ("NextToken", "nextToken") if answer.get(k)), None)
        for _ in range(50):
            if not (field and token and READ.fullmatch(step["operation"]) and "." not in field):
                break
            page = method(**{**parameters, token: answer[token]})
            merged = [*(answer.get(field) or []), *(page.get(field) or [])]
            answer = {**page, field: merged}
            if not answer.get(token):
                break
        return answer

    @staticmethod
    def _delete_all_versions(client, parameters):
        """The bucket keeps versions, so an ordinary delete would leave the object behind."""
        bucket, key = parameters["Bucket"], parameters["Key"]
        answer = client.list_object_versions(Bucket=bucket, Prefix=key)
        found = [v for kind in ("Versions", "DeleteMarkers") for v in answer.get(kind) or [] if v["Key"] == key]
        for version in found:
            client.delete_object(Bucket=bucket, Key=key, VersionId=version["VersionId"])
        return {"deleted": len(found)}

    def _attempt(self, step, saved):
        """One step with its repeats. Returns the answer of the last call and the tally or the run times."""
        parameters = request(step, self.values, saved, self.root)
        retry = step.get("retry") or {}
        tally, reports = Counter(), []
        path = (step.get("record") or {}).get("tally")
        answer = {}
        for _ in range(step["repeat"]):
            for attempt in range(retry.get("times", 1)):
                last = attempt == retry.get("times", 1) - 1
                try:
                    answer = self._send(step, parameters)
                except Exception as error:
                    if last or error_code(error) not in retry.get("codes", ()):
                        raise
                else:
                    if last or not retry.get("until") or pick(answer, retry["until"]):
                        break
                self.sleep(retry.get("seconds", 3))
            if step["operation"] == "invoke":
                reports.append(invocation(answer))
                self.reports = reports  # also there when the function fails
                if answer.get("FunctionError"):
                    raise FunctionError("the function answered with an error; its log group is deleted with the test")
            if path:
                tally[str(pick(answer, path))] += 1
        return answer, dict(tally)

    def _step(self, step, saved):
        """Returns (as expected, facts). A refusal that the step expects is a good result."""
        expected = step["expect"]
        facts = {"call": f"{step['service']} {step['operation']}"}
        self.reports = []
        if (step["service"], step["operation"]) in CREATES:
            self.maybe = resources(step)
        try:
            try:
                answer, tally = self._attempt(step, saved)
            except Exception as error:
                if not step.get("fallback") or error_code(error) != "NoSuchResourceException":
                    raise
                facts["fallback"] = step["fallback"]
                answer, tally = self._attempt({**step, "operation": step["fallback"], "fallback": None}, saved)
        except Exception as error:
            code = error_code(error)
            if not was_refused(error):
                self.created |= self.maybe
            self.maybe = set()
            facts |= {"error": code, "message": str(error)}
            if self.reports:
                facts["invocations"] = self.reports
            return expected != "ok" and code in expected, facts
        self.created |= self.maybe
        self.maybe = set()
        if self.reports:
            facts["invocations"] = self.reports
        if step.get("name"):
            saved[step["name"]] = answer
        facts["answer"] = tally or summarise(answer, step.get("record"))
        return expected == "ok", facts

    def run(self, test):
        result = {"id": test["id"], "test": test["key"], "briefs": test["briefs"], "wave": test["wave"],
                  "result": "go", "go_means": test["go"], "steps": [], "leftovers": []}
        saved = {}
        self.created, self.maybe = set(), set()
        there = self._already_there(test)
        if there:
            return {**result, "result": "error", "reason": there}
        try:
            for step in test["steps"]:
                good, facts = self._step(step, saved)
                result["steps"].append(facts)
                if not good:
                    refused = facts.get("error") in REFUSED or "answer" in facts
                    result["result"] = "no-go" if refused else "error"
                    break
        except BaseException:
            result["result"] = "interrupted"
            self.created |= self.maybe  # the interrupted call may have gone through
            raise
        finally:
            for step in test["cleanup"]:
                if resources(step) <= self.created:
                    result["leftovers"] += self._clean(step, saved)
        return result

    def _already_there(self, test):
        """Why the test may not start, or None. The item in rl-ds-locks is protected by its condition instead."""
        creates = [s for s in test["steps"] if (s["service"], s["operation"]) in CREATES]
        everything = set().union(*map(resources, creates))
        for step in creates:
            for service, name, key in resources(step):
                if key is not None and (service, name, None) in everything:
                    continue  # the bucket itself is new
                name, key = (fill(v, self.values, {}, self.root) for v in (name, key))
                try:
                    found = self._exists(service, name, key)
                except Exception as error:
                    if error_code(error) in GONE:
                        continue
                    return f"cannot tell whether {service} {key or name} exists: {error_code(error)}. Nothing was sent"
                if found:
                    return f"{service} {key or name} was there before the test. It was not touched"
        return None

    def _exists(self, service, name, key):
        if service == "dynamodb":
            return False
        client = self.client(service)
        if service == "lambda":
            client.get_function_configuration(FunctionName=name)
        elif service == "events":
            client.describe_rule(Name=name)
        elif service == "cloudwatch":
            return bool(client.describe_alarms(AlarmNames=[name]).get("MetricAlarms"))
        elif key is not None:
            answer = client.list_object_versions(Bucket=name, Prefix=key)
            return any(v["Key"] == key for k in ("Versions", "DeleteMarkers") for v in answer.get(k) or [])
        else:
            client.head_bucket(Bucket=name)
        return True

    def _clean(self, step, saved):
        # A resource that was never made, or a value that no step returned, leaves nothing to delete.
        label = f"{step['service']} {step['operation']}"
        try:
            self._attempt(step, saved)
        except LookupError:
            return []
        except Exception as error:
            if error_code(error) in GONE:
                return []
            print(f"NOT DELETED: {label}: {error_code(error)}", file=sys.stderr)
            return [f"{label}: {error_code(error)}"]
        return []


def masked(node, masker):
    if isinstance(node, str):
        return masker.text(node)
    if isinstance(node, dict):
        return {masker.text(str(k)): masked(v, masker) for k, v in node.items()}
    if isinstance(node, (list, tuple)):
        return [masked(v, masker) for v in node]
    if node is None or isinstance(node, bool):
        return node
    if isinstance(node, (int, float)):
        return masker.number(node)
    return masker.text(str(node))


# Command line

def show(test):
    marks = [m for m, on in (("WRITES", test["writes"]), ("COSTS", test["costs"]), ("SHOULD", test["should"])) if on]
    when = "manual" if test["manual"] else f"wave {test['wave']}"
    lines = [f"{test['id']}  [{when}{', ' if marks else ''}{', '.join(marks)}]  {test['title']}",
             f"    for {', '.join(test['briefs'])}; go: {test['go']}"]
    if test["manual"]:
        lines.append(f"    not run by this tool: {test['manual']}")
    for part in ("steps", "cleanup"):
        for step in test[part]:
            times = f" x {step['repeat']}" if step["repeat"] != 1 else ""
            text = json.dumps(step["parameters"], sort_keys=True).replace("${account_id}", "<ACCT>")
            lines.append(f"    {'delete: ' if part == 'cleanup' else ''}{step['service']} {step['operation']}{times} "
                         f"{text.replace('${region}', REGION)}")
    return "\n".join(lines)


def select(tests, options):
    wanted = set(options.test or ())
    names = {t["id"] for t in tests} | {t["key"] for t in tests if t["key"]}
    if wanted - names:
        raise ProbeError(f"unknown test: {', '.join(sorted(wanted - names))}")
    chosen = [t for t in tests if options.wave in (None, t["wave"]) or (t["manual"] and not options.run)]
    if wanted:
        return [t for t in chosen if t["id"] in wanted or t["key"] in wanted]
    return [t for t in chosen if not (options.run and t["should"])]


def may_run(test, options, root):
    """None, or why the test stays out of this run."""
    if test["manual"]:
        return test["manual"]
    if test["writes"] and not options.allow_writes:
        return "writes: needs --allow-writes"
    if test["costs"] and not options.allow_costs:
        return "costs money: needs --allow-costs"
    missing = missing_files(test, root)
    if missing:
        return f"build first, not there: {', '.join(missing)}"
    return None


def aws_clients():
    """boto3 only here, so that listing and tests need neither the package nor an identity."""
    import boto3
    from botocore.config import Config

    # A repeated conditional write would be refused by its own first attempt, so the SDK never repeats.
    # An invocation answers only when the function ends, at most after 900 seconds.
    def config(service):
        return Config(retries={"total_max_attempts": 1}, connect_timeout=10,
                      read_timeout=920 if service == "lambda" else 70)

    session = boto3.session.Session(region_name=REGION)
    clients = {}

    def client(service):
        if service not in clients:
            clients[service] = session.client(service, region_name=REGION, config=config(service))
        return clients[service]

    return client


def main(argv, root=ROOT, clients=aws_clients, sleep=time.sleep, now=None):
    parser = argparse.ArgumentParser(description="Probe of Briefs 16 to 20. Without --run it only lists.")
    parser.add_argument("--wave", type=int, choices=WAVES)
    parser.add_argument("--test", action="append", help="an id or a shared test name such as a3-4; repeatable")
    parser.add_argument("--run", action="store_true", help="owner only: send the requests")
    parser.add_argument("--allow-writes", action="store_true", help="owner only: also create and delete")
    parser.add_argument("--allow-costs", action="store_true", help="owner only: also calls that AWS bills")
    options = parser.parse_args(argv)
    try:
        if options.run and options.wave is None:
            raise ProbeError("--run needs --wave: the two waves run under different profiles")
        tests = select(load(root), options)
    except ProbeError as error:
        print(f"probe: {error}", file=sys.stderr)
        return 2
    if not options.run:
        for test in tests:
            print(show(test))
        print(f"{len(tests)} tests listed, nothing was sent. --run belongs to the owner.")
        return 0

    from probe_safety import Masker, write_evidence

    client = clients()
    account = client("sts").get_caller_identity()["Account"]
    masker = Masker(account)
    runner = Runner(client, account, root, sleep)
    results = []
    try:
        for test in tests:
            reason = may_run(test, options, root)
            if reason:
                results.append({"id": test["id"], "test": test["key"], "briefs": test["briefs"],
                                "wave": test["wave"], "result": "not run", "reason": reason})
            else:
                results.append(runner.run(test))
            print(f"{results[-1]['result']:8} {test['id']}", flush=True)
    finally:
        moment = now or datetime.now(timezone.utc)
        record = masked({"schema": "probe-result/v1", "wave": options.wave, "region": REGION,
                         "finished_at": moment.strftime("%Y-%m-%dT%H:%M:%SZ"), "results": results}, masker)
        path = write_evidence(Path(root) / "brief-16" / "handover" / "probe",
                              f"wave-{options.wave}-{moment:%Y-%m-%d}", record, account)
        print(f"written: {path.relative_to(root).as_posix()}")
    failed = [r for r in results if r["result"] in ("error", "interrupted") or r.get("leftovers")]
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
