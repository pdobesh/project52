"""Rollback drill (plan step 15): 12 faulty and 4 good releases in random order.

build(artefact_sha256, drill_run_id, variant) returns a release zip that contains the
drill_run_id. variant is None, "slow" (2 s per request) or "crash" (fails on an unknown
service); neither the zip file names nor any ID may name it.
"""
import hashlib
import secrets

from b17_data.canonical import dumps

from . import canary, gate
from .common import ALARMS, ALIAS_KEY, FUNCTION, ReleaseError, iso, parse_iso
from .release import log_json, publish, put_once
from b17_serve.handler import UNLISTED_SERVICE

# The names of the drill catalogue in the release plan; tools/build_readme.py reads them.
KINDS = ("silently_worse", "slow", "fails_on_unknown_service", "good")
ALARM_OK_WAIT_S = 600


def seed_for(root_seed, *path):
    key = "/".join([str(root_seed), *path]).encode()
    return int.from_bytes(hashlib.sha256(key).digest()[:8], "big")


def _numpy_permutation(seed, n):
    import numpy

    return [int(i) for i in numpy.random.Generator(numpy.random.PCG64(seed)).permutation(n)]


def schedule(drill_set, released_sha256, silent, good, permutation=_numpy_permutation):
    """16 runs as (kind, artefact, variant), ordered by the seed rule."""
    if len(silent) != 4 or len(good) != 4 or len({*silent, *good, released_sha256}) != 9:
        raise ReleaseError("need 4 silent and 4 good artefacts, all different")
    runs = [("silently_worse", sha, None) for sha in silent]
    runs += [("slow", released_sha256, "slow")] * 4
    runs += [("fails_on_unknown_service", released_sha256, "crash")] * 4
    runs += [("good", sha, None) for sha in good]
    seed = seed_for(20270101, "release", "drill", drill_set, "order")
    return [runs[i] for i in permutation(seed, len(runs))]


def unlisted_service_tasks(replay_tasks, n=60):
    """Requests with a service the model has never seen; only the crash variant minds them."""
    return [dict(task, service=UNLISTED_SERVICE) for task in replay_tasks[:n]]


def new_drill_run_id(clock):
    return f"dr-{clock.now().strftime('%Y%m%dT%H%M%SZ')}-{secrets.token_hex(4)}"


def check_released(deps, released):
    """The released version must still hold the released package, not only the model."""
    found = deps.lambda_.code_sha256(FUNCTION, released["version"])
    if found != released["package_sha256"]:
        raise ReleaseError("released version does not hold the released package")


def reset(deps, released, run_id):
    """live on the released version, the original previous_*, both alarms OK."""
    check_released(deps, released)
    keys = ("version", "artefact_sha256", "previous_version", "previous_artefact_sha256")
    prior = dict(deps.registry.get(ALIAS_KEY))
    prior.update({key: released[key] for key in keys})
    canary.point_to(deps, prior, {"state": "live", "run_id": run_id, "alarm_at": None,
                                  "rolled_back_at": None})
    waited = 0
    while any(deps.alarms.state(name) != "OK" for name in ALARMS):
        if waited >= ALARM_OK_WAIT_S:
            raise ReleaseError("alarms did not return to OK; drill aborted")
        deps.clock.sleep(canary.POLL_S)
        waited += canary.POLL_S


def one_run(deps, run_id, drill_run_id, kind, artefact, variant, context):
    """One faulty or good release. A rejection or rollback is a result, not an error."""
    data = context["build"](artefact, drill_run_id, variant)
    version, package_sha256 = publish(deps, data, context["registry_bucket"])
    detail = {"drill_run_id": drill_run_id, "fault": kind, "version": version,
              "package_sha256": package_sha256, "artefact_sha256": artefact,
              "started_at": iso(deps.clock.now()), "stopped_at": "none", "alarm": None,
              "bad_version_requests": 0,
              "seconds_to_alarm": None, "seconds_alarm_to_alias": None}
    check = gate.evaluate(deps.lambda_, version, artefact, context["golden_tasks"],
                          context["golden_labels"], context["p0"], source="drill")
    detail["gate"] = check
    if not check["passed"]:
        # A switched-off or unreachable model also stops at the gate. That says nothing about the
        # release, so it is not a result.
        if check["reason"] != "too_few_correct":
            raise ReleaseError(f"drill aborted: the gate stopped with {check['reason']}, not a result")
        detail["stopped_at"] = "gate"
        return detail
    # Every run gets the same 600 + 60 requests; only the crash variant minds the 60.
    tasks = list(context["replay_tasks"]) + list(context["unknown_service_tasks"])
    result = canary.run(deps, run_id, version, artefact, tasks, context["replay_labels"],
                        source="drill")
    # Replayed requests that the new version answered; failed invocations are not answers.
    detail["bad_version_requests"] = 0 if kind == "good" else result["new_answers"]
    if result["outcome"] == "rolled_back":
        detail["stopped_at"], detail["alarm"] = "alarm", result["alarm"]
        detail["by_function"] = result["by_function"]
        # The job's own rollback says nothing about the function, so it gets no time.
        if result["alarm_at"] and result["by_function"]:
            alarm_at = parse_iso(result["alarm_at"])
            detail["seconds_to_alarm"] = (
                alarm_at - parse_iso(result["weight_set_at"])).total_seconds()
            detail["seconds_alarm_to_alias"] = (
                parse_iso(result["rolled_back_at"]) - alarm_at).total_seconds()
    elif result["outcome"] == "not_promoted":
        if result["reason"] == "no_model_answer":
            raise ReleaseError("drill aborted: the new version gave no model answer, not a result")
        detail["stopped_at"] = "canary"
    return detail


def result_line(run_id, detail, taskset_sha256, plan_sha256):
    stopped = detail["stopped_at"] != "none"
    correct = stopped != (detail["fault"] == "good")
    # The drill tests the rollback function: a rollback made by the job alone does not count.
    if detail["stopped_at"] == "alarm" and not detail.get("by_function"):
        correct = False
    return {"run_id": run_id, "suite_id": "b17-drill", "task_id": detail["drill_run_id"],
            "arm": detail["fault"], "source": "measured", "taskset_sha256": taskset_sha256,
            "plan_sha256": plan_sha256, "config_hash": None, "trial_no": 1,
            "outcome": "correct" if correct else "wrong", "is_correct": correct,
            "violation": False, "synthetic": True, "input_tokens": 0, "output_tokens": 0,
            "cost_usd": "0", "latency_ms": None, "occurred_at": detail["started_at"]}


def run_drill(fresh_deps, run_id, released, runs, context, resume_from=0, log=print):
    """fresh_deps() returns new clients with new credentials; called before every run.

    resume_from is the index (from 0) of the first unfinished run of the schedule.
    """
    lines = []
    check_released(fresh_deps(), released)
    try:
        for index in range(resume_from, len(runs)):
            deps = fresh_deps()
            reset(deps, released, run_id)
            drill_run_id = new_drill_run_id(deps.clock)
            log(f"run {index}: {drill_run_id}")
            # Neither record names the fault. A run that stops half way keeps both.
            marker = {"index": index, "drill_run_id": drill_run_id}
            log_json(deps, run_id, f"{drill_run_id}.start.json", marker)
            try:
                detail = one_run(deps, run_id, drill_run_id, *runs[index], context)
            except Exception as error:
                log_json(fresh_deps(), run_id, f"{drill_run_id}.aborted.json",
                         dict(marker, error=type(error).__name__))
                raise
            detail["index"] = index
            line = result_line(run_id, detail, context["taskset_sha256"],
                               context["plan_sha256"])
            # Written after the run, so nothing names the fault before it has ended.
            log_json(deps, run_id, f"{drill_run_id}.json", {"result": line, "detail": detail})
            # The line alone, for pull_results.py of Brief 16, which reads only NDJSON.
            put_once(deps, deps.runs_bucket, f"release-log/{run_id}/{drill_run_id}.ndjson",
                     (dumps(line) + "\n").encode())
            lines.append({"result": line, "detail": detail})
    finally:
        reset(fresh_deps(), released, run_id)
    return lines
