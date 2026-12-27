import datetime as dt
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from b17_release import canary, release  # noqa: E402
from b17_release.common import (ALARMS, ALIAS_KEY, Conflict, Exists, InvokeError,  # noqa: E402
                                ReleaseError, iso, sha256_hex)

OLD, NEW = "a" * 64, "b" * 64
RUN = "b17-20270112T101500Z-1a2b3c4d"


class Clock:
    def __init__(self):
        self.time = dt.datetime(2027, 1, 12, 10, tzinfo=dt.timezone.utc)

    def now(self):
        return self.time

    def sleep(self, seconds):
        self.time += dt.timedelta(seconds=seconds)


class Alarms:
    def __init__(self):
        self.times = {name: [] for name in ALARMS}
        self.stuck = set()

    def state(self, name):
        return "ALARM" if name in self.stuck else "OK"

    def alarm_times(self, name, since):
        return [t for t in self.times[name] if t >= since]


class Registry:
    def __init__(self, item=None):
        self.items = {ALIAS_KEY: item} if item else {}

    def get(self, key):
        item = self.items.get(key)
        return dict(item) if item else None

    def put_alias(self, item, expected_revision):
        current = self.items.get(ALIAS_KEY)
        if (current and current["revision"]) != expected_revision:
            raise Conflict("revision")
        self.items[ALIAS_KEY] = dict(item)


class Store:
    def __init__(self):
        self.objects = {}

    def put(self, bucket, key, data, if_none_match=True):
        if if_none_match and (bucket, key) in self.objects:
            raise Exists(key)
        self.objects[bucket, key] = data


class Lambda:
    """Every tenth request goes to the weighted version."""

    def __init__(self):
        self.version, self.weights, self.revision, self.count = "1", {}, 0, 0
        self.code = {"1": "0" * 64}
        self.pending = None
        self.behaviour = {}  # version -> dict(artefact, fallback, crash, wrong)
        self.on_request = None

    def get_alias(self, function, name):
        return {"function_version": self.version, "weights": dict(self.weights),
                "revision_id": str(self.revision)}

    def update_alias(self, function, name, version, weights, revision_id=None):
        if revision_id is not None and revision_id != str(self.revision):
            raise Conflict("revision id")
        self.version, self.weights = version, dict(weights)
        self.revision += 1

    def update_code(self, function, data):
        self.pending = data

    def publish_version(self, function):
        version = str(len(self.code) + 1)
        self.code[version] = sha256_hex(self.pending)
        self.behaviour[version] = json.loads(self.pending)
        return version

    def code_sha256(self, function, version):
        return self.code[version]

    def invoke(self, function, qualifier, payload):
        version = qualifier
        if qualifier == "live":
            self.count += 1
            version = self.version
            if self.weights and self.count % 10 == 0:
                version = next(iter(self.weights))
        how = self.behaviour.get(version, {"artefact": OLD})
        if self.on_request:
            self.on_request(self, version, how)
        task = payload["tasks"][0]
        if how.get("crash") and task.get("service") == "unknown":
            raise InvokeError("crash")
        row = {"request_id": f"{self.count:016x}", "task_id": task["task_id"],
               "executed_version": version, "artefact_sha256": how["artefact"],
               "fallback": how.get("fallback", False),
               "pred": "queue_lag" if how.get("wrong") else "crash_loop"}
        return {"executed_version": version, "log_key": "k", "results": [row]}


def item(**changes):
    base = {"model_id": "triage-clf", "artefact_sha256": OLD, "version": "1",
            "previous_artefact_sha256": None, "previous_version": None, "state": "live",
            "run_id": RUN, "updated_at": "2027-01-01T00:00:00Z", "revision": 1,
            "alarm_at": None, "rolled_back_at": None}
    return dict(base, **changes)


def setup(new=None):
    deps = canary.Deps(Lambda(), Registry(item()), Alarms(), Store(), Clock())
    deps.lambda_.code["2"] = "2" * 64
    deps.lambda_.behaviour["2"] = dict({"artefact": NEW}, **(new or {}))
    tasks = [{"task_id": f"{i:016x}"} for i in range(600)]
    labels = {t["task_id"]: "crash_loop" for t in tasks}
    return deps, tasks, labels


def run(deps, tasks, labels):
    return canary.run(deps, RUN, "2", NEW, tasks, labels)


def rollback_function(deps):
    """What rl-ds-model-rollback does when the alias has weights."""
    deps.lambda_.update_alias("f", "live", deps.lambda_.version, {})
    canary.write_item(deps, {"state": "rolled_back", "alarm_at": iso(deps.clock.now()),
                             "rolled_back_at": iso(deps.clock.now())})


def test_promotion():
    deps, tasks, labels = setup()
    result = run(deps, tasks, labels)
    state = deps.registry.get(ALIAS_KEY)
    assert result["outcome"] == "promoted" and result["new_answers"] == 60
    assert (deps.lambda_.version, deps.lambda_.weights) == ("2", {})
    assert (state["version"], state["previous_version"], state["state"]) == ("2", "1", "live")
    (key, data), = deps.store.objects.items()
    assert key[1].startswith("labels/dt=2027-01-12/") and len(data.splitlines()) == 600


def check_rolled_back(deps, result):
    state = deps.registry.get(ALIAS_KEY)
    assert result["outcome"] == "rolled_back", result["outcome"]
    assert (deps.lambda_.version, deps.lambda_.weights) == ("1", {})
    assert (state["version"], state["artefact_sha256"], state["state"]) == ("1", OLD,
                                                                           "rolled_back")


def test_alarm_without_rollback_function():
    deps, tasks, labels = setup()
    deps.lambda_.on_request = lambda lam, version, how: deps.alarms.times[ALARMS[0]].append(
        deps.clock.now()) if version == "2" and not deps.alarms.times[ALARMS[0]] else None
    result = run(deps, tasks, labels)
    check_rolled_back(deps, result)
    assert result["alarm"] == ALARMS[0] and result["by_function"] is False


def test_rollback_function_during_replay():
    deps, tasks, labels = setup()

    def alarm(lam, version, how):
        if version == "2" and lam.weights:
            deps.alarms.times[ALARMS[1]].append(deps.clock.now())
            rollback_function(deps)

    deps.lambda_.on_request = alarm
    result = run(deps, tasks, labels)
    check_rolled_back(deps, result)
    assert result["by_function"] is True


def test_alarm_after_promotion():
    deps, tasks, labels = setup()
    sleep = deps.clock.sleep

    def late(seconds):
        sleep(seconds)
        if seconds == canary.RECHECK_S:
            deps.alarms.times[ALARMS[0]].append(deps.clock.now())

    deps.clock.sleep = late
    check_rolled_back(deps, run(deps, tasks, labels))


def test_rollback_between_item_write_and_alias_move():
    deps, tasks, labels = setup()
    put = deps.registry.put_alias

    def racing(new_item, revision):
        put(new_item, revision)
        if new_item["version"] == "2":
            deps.lambda_.update_alias("f", "live", "1", {})

    deps.registry.put_alias = racing
    check_rolled_back(deps, run(deps, tasks, labels))


def test_rollback_that_the_alarm_history_does_not_show_yet():
    deps, tasks, labels = setup()
    sleep = deps.clock.sleep

    def silent(seconds):
        sleep(seconds)
        if seconds == canary.ALARM_WAIT_S:
            rollback_function(deps)

    deps.clock.sleep = silent
    check_rolled_back(deps, run(deps, tasks, labels))


def test_not_promoted_on_fallback_or_no_answer():
    for new, count in (({"fallback": True}, 600), ({}, 5)):
        deps, tasks, labels = setup(new)
        result = run(deps, tasks[:count], labels)
        state = deps.registry.get(ALIAS_KEY)
        assert result["outcome"] == "not_promoted"
        assert (deps.lambda_.version, deps.lambda_.weights, state["state"]) == ("1", {}, "live")


def test_preflight_and_cleanup():
    deps, tasks, labels = setup()
    deps.alarms.stuck.add(ALARMS[0])
    try:
        run(deps, tasks, labels)
    except ReleaseError:
        pass
    else:
        raise AssertionError("alarm ignored")
    deps.alarms.stuck.clear()

    def die(lam, version, how):
        if lam.count == 50:
            raise KeyboardInterrupt

    deps.lambda_.on_request = die
    try:
        run(deps, tasks, labels)
    except KeyboardInterrupt:
        pass
    state = deps.registry.get(ALIAS_KEY)
    assert (deps.lambda_.weights, state["state"], state["version"]) == ({}, "live", "1")


def manifest(sha):
    return {"artefact_sha256": sha, "taskset_sha256": "t",
            "metrics": {"oof_correct": 170, "oof_n": 200}}


def package(artefact, **how):
    return json.dumps(dict(how, artefact=artefact), sort_keys=True).encode()


def test_release_and_gate_rejection():
    for wrong, outcome in ((False, "promoted"), (True, "gate_rejected")):
        deps, tasks, labels = setup()
        golden = tasks[:200]
        record = release.release(
            deps, RUN, manifest(NEW), lambda sha: package(sha, wrong=wrong), golden,
            {t["task_id"]: "crash_loop" for t in golden}, tasks, labels, "reg", None)
        assert record["outcome"] == outcome, record
        assert ("rl-ds-runs", f"release-log/{RUN}/release.json") in deps.store.objects
        if wrong:
            assert deps.lambda_.count == 0 and deps.lambda_.version == "1"


def test_demo_returns_to_version_one():
    deps, tasks, _ = setup()
    deps.registry = Registry()
    record = release.demo(deps, RUN, NEW, package, tasks, "reg")
    state = deps.registry.get(ALIAS_KEY)
    assert record["answered"] == 10 and record["evidence"] == f"ev:model:triage-clf@{NEW[:16]}"
    assert (deps.lambda_.version, state["version"], state["previous_version"]) == ("1", "1", None)
    assert record["inference_log_keys"] == ["k"] * 10  # BRIEF step 10


def test_demo_needs_the_inference_log():
    deps, tasks, _ = setup()
    deps.registry = Registry()
    invoke = deps.lambda_.invoke
    deps.lambda_.invoke = lambda *args: dict(invoke(*args), log_key=None)
    try:
        release.demo(deps, RUN, NEW, package, tasks, "reg")
    except ReleaseError as error:
        assert "inference log" in str(error)
    else:
        raise AssertionError("accepted")


if __name__ == "__main__":
    for name, test in list(globals().items()):
        if name.startswith("test_"):
            test()
            print("ok", name)


def test_a_failed_invocation_is_never_promoted():
    deps, tasks, labels = setup()
    invoke = deps.lambda_.invoke
    failed = []

    def once(function, qualifier, payload):
        answer = invoke(function, qualifier, payload)
        if answer["executed_version"] == "2" and not failed:
            failed.append(1)
            raise InvokeError("boom")
        return answer

    deps.lambda_.invoke = once
    result = run(deps, tasks, labels)
    assert (result["outcome"], result["reason"]) == ("not_promoted", "invocation_errors")
    assert (deps.lambda_.version, deps.lambda_.weights) == ("1", {})


def test_a_silent_rollback_stays_recorded_when_no_call_was_answered():
    deps, tasks, labels = setup()
    sleep = deps.clock.sleep

    def silent(seconds):
        sleep(seconds)
        if seconds == canary.ALARM_WAIT_S:
            rollback_function(deps)

    deps.clock.sleep = silent
    check_rolled_back(deps, run(deps, tasks[:5], labels))
