import json
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent), str(HERE.parent / "tools")]

import check_leftovers  # noqa: E402
import switch_drill  # noqa: E402
import test_canary as fake  # noqa: E402
from b17_release import drill, predictions, verify  # noqa: E402
from b17_release.common import ALARMS, ALIAS_KEY, ReleaseError  # noqa: E402

RELEASED = "c" * 64
SILENT = [str(i) * 64 for i in range(1, 5)]
GOOD = [str(i) * 64 for i in range(5, 9)]


def reverse(seed, n):
    return list(range(n))[::-1]


def world():
    deps = fake.canary.Deps(fake.Lambda(), None, fake.Alarms(), fake.Store(), fake.Clock())
    deps.lambda_.code["2"] = fake.sha256_hex(b"released")
    deps.lambda_.version = "2"
    deps.lambda_.behaviour["2"] = {"artefact": RELEASED}
    deps.registry = fake.Registry(fake.item(version="2", artefact_sha256=RELEASED,
                                            previous_version="1",
                                            previous_artefact_sha256=fake.OLD))
    released = {"version": "2", "package_sha256": deps.lambda_.code["2"],
                "artefact_sha256": RELEASED, "previous_version": "1",
                "previous_artefact_sha256": fake.OLD}

    def alarm(name):
        deps.alarms.times[name].append(deps.clock.now())
        if deps.lambda_.weights:  # the rollback function acts on the first alarm
            fake.rollback_function(deps)

    def on_request(lam, version, how):
        if how.get("variant") == "slow" and lam.weights and version in lam.weights:
            alarm(ALARMS[1])

    def build(artefact, drill_run_id, variant):
        return fake.package(artefact, run=drill_run_id, variant=variant,
                            wrong=artefact in SILENT, crash=variant == "crash")

    invoke = deps.lambda_.invoke

    def crashing(function, qualifier, payload):
        try:
            return invoke(function, qualifier, payload)
        except fake.InvokeError:
            alarm(ALARMS[0])
            raise

    deps.lambda_.on_request, deps.lambda_.invoke = on_request, crashing
    tasks = [{"task_id": f"{i:016x}"} for i in range(600)]
    labels = {t["task_id"]: "crash_loop" for t in tasks}
    context = {"build": build, "registry_bucket": "reg", "golden_tasks": tasks[:200],
               "golden_labels": {t["task_id"]: "crash_loop" for t in tasks[:200]},
               "p0": 0.85, "replay_tasks": tasks,
               "unknown_service_tasks": [dict(t, service="unknown") for t in tasks[:60]],
               "replay_labels": labels, "taskset_sha256": "d" * 64, "plan_sha256": "e" * 64}
    return deps, released, context


def test_sixteen_runs():
    deps, released, context = world()
    runs = drill.schedule("set", RELEASED, SILENT, GOOD, reverse)
    logged = []
    lines = drill.run_drill(lambda: deps, fake.RUN, released, runs, context, log=logged.append)
    assert len(lines) == 16 and all(line["result"]["is_correct"] for line in lines)
    assert len({line["detail"]["package_sha256"] for line in lines}) == 16
    where = {(line["detail"]["fault"], line["detail"]["stopped_at"]) for line in lines}
    assert where == {("silently_worse", "gate"), ("slow", "alarm"),
                     ("fails_on_unknown_service", "alarm"), ("good", "none")}
    assert not any(kind in text for text in logged for kind in drill.KINDS)
    state = deps.registry.get(ALIAS_KEY)
    assert (deps.lambda_.version, deps.lambda_.weights) == ("2", {})
    assert (state["artefact_sha256"], state["previous_version"], state["state"]) == (
        RELEASED, "1", "live")


def test_resume_skips_finished_runs():
    deps, released, context = world()
    runs = drill.schedule("set", RELEASED, SILENT, GOOD, reverse)
    lines = drill.run_drill(lambda: deps, fake.RUN, released, runs, context, resume_from=14,
                            log=lambda _: None)
    assert [line["detail"]["index"] for line in lines] == [14, 15]


def rejected(call):
    try:
        call()
    except ReleaseError:
        return True
    return False


def test_same_artefact_other_package_is_refused():
    deps, released, context = world()
    deps.lambda_.code["2"] = fake.sha256_hex(b"same model, other package")
    deps.lambda_.version = "1"
    assert rejected(lambda: drill.run_drill(lambda: deps, fake.RUN, released, [], context))
    assert deps.lambda_.version == "1"


def test_stuck_alarm_aborts():
    deps, released, _ = world()
    deps.alarms.stuck.add(ALARMS[0])
    assert rejected(lambda: drill.reset(deps, released, fake.RUN))


def test_switch_drill_restores_the_switch():
    for delay, passed in ((4, True), (15, False), (99, False)):
        clock, values = fake.Clock(), []
        off = []

        class Model:
            def invoke(self, function, qualifier, payload):
                old = off and (clock.now() - off[0]).total_seconds() >= delay
                return {"results": [{"fallback": bool(old)}]}

        def put_parameter(**args):
            values.append(args["Value"])
            off.append(clock.now())

        result = switch_drill.run(Model(), SimpleNamespace(put_parameter=put_parameter), {}, clock)
        assert result["passed"] is passed and values == ["false", "true"], result


def test_switch_drill_keeps_an_earlier_result(tmp_path):
    out = tmp_path / "b17-switch.json"
    out.write_text("failed run", encoding="utf-8")
    # Refused before the task file is read and before any client is built.
    assert switch_drill.main(["no-such-file", "--out", str(out)]) == 2
    assert out.read_text(encoding="utf-8") == "failed run"


def test_leftovers_are_listed_and_masked():
    def pages(*found):
        return SimpleNamespace(paginate=lambda **_: list(found))

    account = "1" * 12
    logs = SimpleNamespace(get_paginator=lambda _: pages(
        {"logGroups": [{"logGroupName": "/aws/lambda/rl-ds-model"}]}))
    ssm = SimpleNamespace(describe_parameters=lambda **_: {"Parameters": []})
    asked = []

    def describe_alarms(**args):
        asked.append(args)
        return {"MetricAlarms": [{"AlarmName": "rl-ds-probe-alarm"}]}

    cloudwatch = SimpleNamespace(describe_alarms=describe_alarms)
    s3 = SimpleNamespace(get_paginator=lambda _: pages({"Versions": [{}, {}]}))
    table = SimpleNamespace(query=lambda **_: {"Items": [{"item_id": f"alias#{account}"}]})
    lines = check_leftovers.collect(logs, ssm, cloudwatch, s3, table,
                                    {"registry": "r", "runs": "s"})
    assert "registry item alias#<ACCT>" in lines and len(lines) == 10, lines
    assert asked == [{"AlarmNames": ["rl-ds-model-errors", "rl-ds-model-duration",
                                     "rl-ds-probe-alarm"]}]
    assert "alarm rl-ds-probe-alarm" in lines


def test_verify_rejects_before_loading():
    with tempfile.TemporaryDirectory() as folder:
        model = Path(folder) / "model.onnx"
        model.write_bytes(b"\x08\x07model")
        sha = fake.sha256_hex(model.read_bytes())
        manifest = {"artefact_sha256": sha}

        def check(expected=sha, attested=lambda path: True):
            try:
                verify.verify_release(model, model, manifest, expected, attested)
            except verify.Rejected as error:
                return error.check
            return None

        assert check() is None
        assert check(expected="0" * 64) == "digest"
        assert check(attested=lambda path: False) == "model_attestation"
        model.write_bytes(bytes([0x80, 4]) + b"N.")
        assert check() == "pickle"

        def missing(*args, **kwargs):
            raise FileNotFoundError("gh")

        try:
            verify.gh_verify(model, "o/r", runner=missing)
        except verify.ToolError:
            pass
        else:
            raise AssertionError("a missing gh counted as a result")


def test_predictions():
    registry = fake.Registry(fake.item(artefact_sha256=RELEASED))
    task = {f"x_{i:02d}": 0.0 for i in range(1, 11)}
    task.update({f"f_{i:02d}": 0.0 for i in range(1, 7)})
    tasksets = {name: ("d" * 64 if name == "triage-v1" else "e" * 64,
                       {split: [dict(task, task_id=f"{name}-{split}")] for split in splits})
                for name, splits in predictions.SPLITS.items()}
    lines = predictions.build(registry, fake.RUN, tasksets, "queue_lag",
                              lambda tasks: [[0, 0, 1, 0, 0, 0]] * len(tasks))
    assert len(lines) == 15
    model = [line for line in lines if line["arm"] == "model"]
    assert all(line["pred"] == "crash_loop" and line["artefact_sha256"] == RELEASED
               for line in model)
    assert json.loads(predictions.to_ndjson(lines).splitlines()[0])["p"] is None
    registry.items[ALIAS_KEY]["state"] = "canary"
    assert rejected(lambda: predictions.build(registry, fake.RUN, tasksets, "x", None))


if __name__ == "__main__":
    for name, test in list(globals().items()):
        if name.startswith("test_"):
            test()
            print("ok", name)


def test_a_gate_stopped_by_the_switch_is_not_a_result():
    deps, released, context = world()
    build = context["build"]
    invoke = deps.lambda_.invoke

    def switched_off(function, qualifier, payload):
        answer = invoke(function, qualifier, payload)
        for row in answer["results"]:
            row["fallback"] = True
        return answer

    deps.lambda_.invoke, context["build"] = switched_off, build
    runs = drill.schedule("set", RELEASED, SILENT, GOOD, reverse)
    assert rejected(lambda: drill.run_drill(lambda: deps, fake.RUN, released, runs, context,
                                            log=lambda _: None))
    names = [key[1] for key in deps.store.objects]
    assert [n for n in names if n.endswith(".aborted.json")]
    assert [n for n in names if n.endswith(".start.json")]
    assert not [n for n in names if n.endswith(".ndjson") and "/dr-" in n]


def test_a_rollback_without_the_function_does_not_count():
    detail = {"drill_run_id": "dr-x", "fault": "slow", "stopped_at": "alarm", "by_function": False,
              "started_at": "2027-01-12T10:00:00Z"}
    assert drill.result_line(fake.RUN, detail, "d" * 64, "e" * 64)["is_correct"] is False
    detail["by_function"] = True
    assert drill.result_line(fake.RUN, detail, "d" * 64, "e" * 64)["is_correct"] is True
