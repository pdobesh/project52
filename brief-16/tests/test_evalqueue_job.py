"""Lease, AWS backend with stub clients, the wrapper of the workflow and the workflow file. No AWS."""

import re
import threading
from pathlib import Path

import pytest
import yaml
from evalqueue import Attempt, Queue, Refused, job
from evalqueue.aws import AwsBackend, DynamoLeaseStore, read_rpm_cap
from evalqueue.base import EXIT_REFUSED, BackendError, CapReached, ModelCallError, ObjectExists, RunSettings, mask
from evalqueue.fake import FakeClock, FakeLeaseStore
from evalqueue.lease import Keeper, LeaseClient

REPO = Path(__file__).resolve().parents[2]
WORKFLOW = REPO / ".github" / "workflows" / "evals-live.yml"
RUN = "b16-20270113T220000Z-5e6f7a8b"
# Built at run time, so that no file holds 12 digits in a row.
ACCOUNT = "1234" * 3


class AwsError(Exception):
    def __init__(self, code, message=""):
        super().__init__(message)
        self.response = {"Error": {"Code": code, "Message": message}}


class StubDynamo:
    """Understands exactly the conditions that aws.py sends."""

    def __init__(self):
        self.tables = {"rl-ds-locks": {}, "rl-ds-budget": {}}

    def _item(self, table, key):
        ((_, value),) = key.items()
        return self.tables[table], value["S"]

    @staticmethod
    def _holds(condition, item, values):
        checks = {
            "attribute_not_exists(lock_id)": lambda: item is None,
            "expires_at < :now": lambda: item and int(item["expires_at"]["N"]) < int(values[":now"]["N"]),
            "holder = :me": lambda: item and item["holder"] == values[":me"],
            "attribute_not_exists(calls)": lambda: item is None,
            "calls < :cap": lambda: item and int(item["calls"]["N"]) < int(values[":cap"]["N"]),
        }
        return any(checks[part]() for part in condition.split(" OR "))

    def _check(self, table, key, condition, values):
        items, name = self._item(table, key)
        if not self._holds(condition, items.get(name), values):
            raise AwsError("ConditionalCheckFailedException")
        return items, name

    def update_item(self, TableName, Key, UpdateExpression, ConditionExpression, ExpressionAttributeValues):
        items, name = self._check(TableName, Key, ConditionExpression, ExpressionAttributeValues)
        item = items.setdefault(name, {})
        if UpdateExpression == "ADD calls :one":
            item["calls"] = {"N": str(int(item.get("calls", {"N": "0"})["N"]) + 1)}
            return
        for part in UpdateExpression.removeprefix("SET ").split(", "):
            field, value = part.split(" = ")
            item[field] = ExpressionAttributeValues[value]

    def delete_item(self, TableName, Key, ConditionExpression, ExpressionAttributeValues):
        items, name = self._check(TableName, Key, ConditionExpression, ExpressionAttributeValues)
        del items[name]

    def get_item(self, TableName, Key, ConsistentRead):
        assert ConsistentRead
        items, name = self._item(TableName, Key)
        return {"Item": items[name]} if name in items else {}


class Body:
    def __init__(self, data):
        self.data = data

    def read(self):
        return self.data


class StubS3:
    def __init__(self):
        self.objects = {}

    def put_object(self, Bucket, Key, Body, IfNoneMatch, ContentType):
        assert IfNoneMatch == "*"
        if Key in self.objects:
            raise AwsError("PreconditionFailed")
        self.objects[Key] = Body

    def get_object(self, Bucket, Key):
        if Key not in self.objects:
            raise AwsError("NoSuchKey")
        return {"Body": Body(self.objects[Key])}

    def list_objects_v2(self, Bucket, Prefix, ContinuationToken="0"):
        keys = sorted(key for key in self.objects if key.startswith(Prefix))
        start = int(ContinuationToken)
        page = {"Contents": [{"Key": key} for key in keys[start : start + 2]], "IsTruncated": len(keys) > start + 2}
        return {**page, "NextContinuationToken": str(start + 2)}


class StubBedrock:
    def __init__(self, error=None):
        self.error = error

    def converse(self, **request):
        if self.error:
            raise self.error
        return {"usage": {}}


STORES = {"fake": FakeLeaseStore, "dynamodb": lambda: DynamoLeaseStore(StubDynamo())}


@pytest.fixture(params=STORES)
def lease_store(request):
    return STORES[request.param]()


# Lease


def test_a_second_holder_is_refused_until_the_lease_is_released(lease_store):
    clock = FakeClock()
    first, second = LeaseClient(lease_store, "one", clock), LeaseClient(lease_store, "two", clock)
    assert first.take()
    assert not second.take()
    assert first.seconds_left() == 300 and second.seconds_left() == 0
    assert first.release()
    assert second.take()


def test_only_the_holder_renews_and_releases(lease_store):
    clock = FakeClock()
    first, second = LeaseClient(lease_store, "one", clock), LeaseClient(lease_store, "two", clock)
    first.take()
    clock.advance(60)
    assert not second.renew() and not second.release()
    assert first.seconds_left() == 240
    assert first.renew()
    assert first.seconds_left() == 300


def test_an_expired_lease_can_be_taken_over_but_not_a_valid_one(lease_store):
    clock = FakeClock()
    first, second = LeaseClient(lease_store, "one", clock), LeaseClient(lease_store, "two", clock)
    first.take()
    clock.advance(299)
    assert not second.take()
    clock.advance(2)
    assert first.seconds_left() == 0
    assert second.take()
    assert not first.renew() and not first.release()
    assert second.seconds_left() == 300


def test_keeper_renews_goes_on_after_an_error_and_ends_when_the_lease_is_lost():
    clock, store, log = FakeClock(), FakeLeaseStore(), []
    lease = LeaseClient(store, "one", clock)
    lease.take()
    keeper = Keeper(lease, log=log.append)
    assert keeper.every == 60
    clock.advance(60)
    assert keeper.step() and lease.seconds_left() == 300
    store.fail = True
    assert keeper.step() and not keeper.lost
    store.fail = False
    store.item = ("two", store.item[1])
    assert not keeper.step() and keeper.lost
    assert len(log) == 2


def test_keeper_works_in_the_background():
    renewed = threading.Event()

    class Store(FakeLeaseStore):
        def renew(self, *args):
            renewed.set()
            return super().renew(*args)

    lease = LeaseClient(Store(), "one", FakeClock())
    lease.take()
    with Keeper(lease, every=0.01) as keeper:
        assert renewed.wait(5)
    assert not keeper._thread.is_alive()


# AWS backend


def aws(cap=2, error=None, dynamo=None):
    clock = FakeClock()
    clients = {"s3": StubS3(), "dynamodb": dynamo or StubDynamo(), "bedrock-runtime": StubBedrock(error)}
    settings = RunSettings(RUN, "one", cap, job.job_deadline(clock.now()))
    return AwsBackend(settings, "bucket", clients.__getitem__, clock)


def test_budget_is_one_counter_per_brief_and_stops_at_the_cap():
    dynamo = StubDynamo()
    backend = aws(dynamo=dynamo)
    assert backend.calls_used() == 0
    backend.count_call()
    aws(dynamo=dynamo).count_call()
    assert backend.calls_used() == 2
    with pytest.raises(CapReached):
        backend.count_call()
    assert backend.calls_used() == 2 and list(dynamo.tables["rl-ds-budget"]) == ["brief-16"]


def test_a_cap_of_zero_allows_no_first_call():
    with pytest.raises(CapReached):
        aws(cap=0).count_call()


def test_objects_are_written_once_below_the_run_prefix():
    backend = aws()
    for name in ("attempts/a", "attempts/b", "attempts/c", "run.json"):
        backend.put_once(name, name.encode())
    with pytest.raises(ObjectExists):
        backend.put_once("attempts/a", b"other")
    assert backend.get("attempts/a") == b"attempts/a" and backend.get("missing") is None
    assert backend.list_names("attempts/") == ["attempts/a", "attempts/b", "attempts/c"]  # over two pages
    assert all(key.startswith(f"runs/brief-16/{RUN}/") for key in backend.s3.objects)


class PrefixOnlyS3(StubS3):
    """S3 for a role that lists only with a prefix: GetObject of a key that does not exist is denied."""

    def get_object(self, Bucket, Key):
        if Key not in self.objects:
            raise AwsError("AccessDenied")
        return super().get_object(Bucket, Key)


def test_a_missing_object_is_none_also_when_s3_answers_access_denied():
    backend = aws()
    backend.s3 = PrefixOnlyS3()
    backend.put_once("run.json.old", b"x")  # the same start of the name is not the same object
    assert backend.get("run.json") is None
    backend.put_once("run.json", b"{}")
    assert backend.get("run.json") == b"{}"


@pytest.mark.parametrize("list_denied", [False, True])
def test_a_read_that_is_really_denied_stays_an_error(list_denied):
    class Denied(StubS3):
        def get_object(self, Bucket, Key):
            raise AwsError("AccessDenied")

        def list_objects_v2(self, **request):
            if list_denied:
                raise AwsError("AccessDenied")
            return super().list_objects_v2(**request)

    backend = aws()
    backend.s3 = Denied()
    backend.put_once("run.json", b"{}")
    with pytest.raises(BackendError, match="AccessDenied"):
        backend.get("run.json")


def test_a_resume_of_a_run_that_never_started_is_refused_not_an_aws_error():
    backend = aws()
    backend.s3 = PrefixOnlyS3()
    queue = Queue("b16-ab", backend, "a" * 64, "c0ffee11", resume=True)
    assert queue.run([Attempt("task-1", 1, ("A",))], lambda attempt, call: []) == EXIT_REFUSED


def test_the_queue_runs_on_the_aws_backend():
    backend = aws(cap=3)
    backend.lease.take()

    def handle(attempt, call):
        call(messages=[])
        return [
            {"arm": "A", "outcome": "wrong", "is_correct": False, "violation": False, "input_tokens": 1,
             "output_tokens": 1, "cost_usd": "0.000001", "latency_ms": None}
        ]  # fmt: skip

    work = [Attempt(f"task-{i}", 1, ("A",)) for i in range(4)]
    assert Queue("b16-ab", backend, "a" * 64, "c0ffee11").run(work, handle) == 3
    assert backend.calls_used() == 3 and len(backend.list_names("attempts/")) == 3


def test_errors_are_masked_and_a_validation_error_shows_only_its_code():
    denied = AwsError("AccessDeniedException", f"arn:aws:sts::{ACCOUNT}:assumed-role/x may not; account {ACCOUNT}")
    with pytest.raises(ModelCallError) as caught:
        aws(error=denied).converse()
    assert ACCOUNT not in str(caught.value) and "AccessDeniedException" in str(caught.value)
    with pytest.raises(ModelCallError) as caught:
        aws(error=AwsError("ValidationException", "SECRET")).converse()
    assert str(caught.value) == "model call: ValidationException"


def test_mask_keeps_hashes_and_run_ids():
    text = f"{RUN} {'1' * 64} 0.{ACCOUNT}"
    assert mask(text) == text
    assert mask(f"id {ACCOUNT}, 1234-1234-1234") == "id <ACCT>, <ACCT>"


def test_rpm_cap_must_be_readable():
    class Ssm:
        def __init__(self, value):
            self.value = value

        def get_parameter(self, Name):
            if self.value is None:
                raise AwsError("ParameterNotFound")
            return {"Parameter": {"Value": self.value}}

    assert read_rpm_cap(Ssm("8")) == 8
    for value in (None, "fast"):
        with pytest.raises(BackendError):
            read_rpm_cap(Ssm(value))


# The wrapper of the workflow


@pytest.fixture
def root(tmp_path):
    for brief in (16, 17):
        script = tmp_path / f"brief-{brief}" / "evals" / "run_live.sh"
        script.parent.mkdir(parents=True)
        script.write_text("exit 0\n")
    return tmp_path


def environ(**changes):
    return {
        "INPUT_BRIEF": "16", "INPUT_SUITE": "ab", "INPUT_RESUME_RUN_ID": "", "GITHUB_RUN_ID": "77",
        "GITHUB_RUN_ATTEMPT": "1", "EVALQ_RUNS_BUCKET": "bucket", **changes,
    }  # fmt: skip


@pytest.mark.parametrize(
    "bad",
    [
        {"INPUT_BRIEF": "19"},
        {"INPUT_BRIEF": "18"},  # no script in this checkout
        {"INPUT_BRIEF": "../16"},
        {"INPUT_SUITE": "ab; id"},
        {"INPUT_SUITE": "$(id)"},
        {"INPUT_SUITE": "--resume"},
        {"INPUT_SUITE": "ab\n"},
        {"INPUT_SUITE": ""},
        {"INPUT_RESUME_RUN_ID": "b17-20270113T220000Z-5e6f7a8b"},
        {"INPUT_RESUME_RUN_ID": f"{RUN}/../x"},
    ],
)
def test_bad_inputs_are_refused(root, bad):
    with pytest.raises(Refused):
        job.check_inputs(environ(**bad), root)


def test_good_inputs_pass(root):
    assert job.check_inputs(environ(), root) == (16, "ab", None)
    assert job.check_inputs(environ(INPUT_RESUME_RUN_ID=RUN), root) == (16, "ab", RUN)


def start_job(root, store, code=0, clock=None, rpm=lambda: 8, **changes):
    seen = {}

    def start(command, cwd, env):
        seen.update(command=command, cwd=cwd, env=env, lease=store.item)
        if isinstance(code, BaseException):
            raise code
        return code

    result = job.run(environ(**changes), store, rpm, clock=clock or FakeClock(), root=root, start=start)
    return result, seen


def test_the_script_runs_under_the_lease_and_gets_a_usable_environment(root):
    store = FakeLeaseStore()
    code, seen = start_job(root, store)
    assert code == 0 and seen["lease"][0] == "gha-77-1" and store.item is None
    assert seen["command"] == ["bash", "evals/run_live.sh", "ab"] and seen["cwd"].endswith("brief-16")
    assert not any(name.startswith("INPUT_") for name in seen["env"])
    backend = AwsBackend.from_env(seen["env"], lambda service: None)
    assert backend.settings.call_cap == 2000 and backend.settings.rpm_cap == 8
    assert (backend.settings.deadline - FakeClock().now()).total_seconds() == 300 * 60
    with pytest.raises(Refused):
        AwsBackend.from_env({**seen["env"], "EVALQ_RUNS_PREFIX": "runs/brief-17/x/"}, lambda service: None)
    with pytest.raises(Refused):
        AwsBackend.from_env({**seen["env"], "EVALQ_CALL_CAP": "2001"}, lambda service: None)


def test_a_resume_keeps_the_run_id_and_75_is_explained(root, tmp_path):
    summary = tmp_path / "summary.md"
    code, seen = start_job(root, FakeLeaseStore(), 75, INPUT_RESUME_RUN_ID=RUN, GITHUB_STEP_SUMMARY=str(summary))
    assert code == 75 and seen["env"]["EVALQ_RUN_ID"] == RUN and seen["command"][-2:] == ["--resume", RUN]
    assert f"resume_run_id `{RUN}`" in summary.read_text()


@pytest.mark.parametrize("failure", [1, RuntimeError("broken"), KeyboardInterrupt()], ids=["code", "error", "cancel"])
def test_the_lease_is_released_after_a_failure(root, failure):
    store = FakeLeaseStore()
    if isinstance(failure, int):
        assert start_job(root, store, failure)[0] == failure
    else:
        with pytest.raises(type(failure)):
            start_job(root, store, failure)
    assert store.item is None


def test_a_second_job_is_refused_while_the_first_holds_the_lease(root, capsys):
    clock, store = FakeClock(), FakeLeaseStore()
    LeaseClient(store, "gha-76-1", clock).take()
    code, seen = start_job(root, store, clock=clock)
    assert code == 4 and seen == {} and store.item[0] == "gha-76-1"
    assert "No model call was made" in capsys.readouterr().out
    clock.advance(301)
    assert start_job(root, store, clock=clock)[0] == 0


@pytest.mark.parametrize("value", [0, 9])
def test_an_unusable_rate_stops_the_job_before_the_lease(root, value):
    store = FakeLeaseStore()
    with pytest.raises(Refused):
        start_job(root, store, rpm=lambda: value)
    assert store.item is None


# The workflow file


def test_workflow():
    flow = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))
    on = flow[True]  # YAML reads the key `on` as true
    assert list(on) == ["workflow_dispatch"]
    assert set(on["workflow_dispatch"]["inputs"]) == {"brief", "suite", "resume_run_id"}
    assert flow["permissions"] == {"contents": "read"}
    assert "github.run_id" in flow["concurrency"]["group"] and flow["concurrency"]["cancel-in-progress"] is False
    ((_, only),) = flow["jobs"].items()
    assert only["permissions"] == {"contents": "read", "id-token": "write"}
    assert 300 < only["timeout-minutes"] < 360 and only["runs-on"] == "ubuntu-24.04"
    assert only["if"] == "github.ref == 'refs/heads/main'"
    scripts = "\n".join(step.get("run", "") for step in only["steps"])
    assert "${{" not in scripts
    assert "oidc_env.sh rl-ds-ci-eval 21600" in scripts
    installs = [line for line in scripts.splitlines() if "pip install" in line]
    assert installs and all("--require-hashes --no-deps" in line for line in installs)
    settings = (REPO / "docs" / "lab-settings.md").read_text(encoding="utf-8")
    uses = [step["uses"] for step in only["steps"] if "uses" in step]
    assert uses and all(re.search(r"@[0-9a-f]{40}$", use) and use in settings for use in uses)
    assert only["steps"][-1]["if"].startswith("always()") and only["steps"][-1]["run"].endswith("job release")
