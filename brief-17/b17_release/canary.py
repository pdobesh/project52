"""Weighted alias, replay, alarm check, promotion or rollback (plan step 14)."""
from dataclasses import dataclass

from b17_data.canonical import dumps

from .common import (ALARMS, ALIAS, ALIAS_KEY, CANARY_WEIGHT, FUNCTION, MODEL_ID, Conflict,
                     Exists, ReleaseError, iso, parse_iso)
from .replay import delayed_labels, replay

ALARM_WAIT_S = 180
ROLLBACK_WAIT_S = 60
RECHECK_S = 60
POLL_S = 5


@dataclass
class Deps:
    lambda_: object
    registry: object
    alarms: object
    store: object
    clock: object
    runs_bucket: str = "rl-ds-runs"


def write_item(deps, changes, base=None):
    """Conditional write of alias#live on the current revision; base replaces its fields."""
    current = deps.registry.get(ALIAS_KEY)
    item = dict(base or current or {})
    item.update(changes)
    item["model_id"] = MODEL_ID
    item["revision"] = 1 if current is None else current["revision"] + 1
    item["updated_at"] = iso(deps.clock.now())
    deps.registry.put_alias(item, None if current is None else current["revision"])
    return item


def fired(deps, since):
    """Alarms that went to ALARM since the canary started, as (time, name)."""
    since = since.replace(microsecond=0)
    return sorted((moment, name) for name in ALARMS
                  for moment in deps.alarms.alarm_times(name, since) if moment >= since)


def point_to(deps, prior, changes):
    """Move live to the prior version without weights and record it; retries conflicts."""
    for attempt in range(3):
        try:
            alias = deps.lambda_.get_alias(FUNCTION, ALIAS)
            if alias["weights"] or alias["function_version"] != prior["version"]:
                deps.lambda_.update_alias(FUNCTION, ALIAS, prior["version"], {},
                                          alias["revision_id"])
            current = deps.registry.get(ALIAS_KEY)
            if (current["state"] == changes.get("state") == "rolled_back"
                    and current["run_id"] == changes.get("run_id")
                    and current["version"] == prior["version"]):
                return current
            return write_item(deps, changes, base=prior)
        except Conflict:
            if attempt == 2:
                raise


def restore(deps, prior):
    """Cleanup step: put live and alias#live back to what they were before the run."""
    changes = {key: value for key, value in prior.items() if key not in ("revision", "updated_at")}
    return point_to(deps, prior, changes)


def preflight(deps):
    for name in ALARMS:
        if deps.alarms.state(name) != "OK":
            raise ReleaseError(f"alarm {name} is not OK")
    alias = deps.lambda_.get_alias(FUNCTION, ALIAS)
    item = deps.registry.get(ALIAS_KEY)
    if item is None:
        raise ReleaseError("alias#live is missing")
    if alias["weights"]:
        raise ReleaseError("alias has weights")
    if alias["function_version"] != item["version"]:
        raise ReleaseError("alias and alias#live disagree")
    return item


def run(deps, run_id, version, artefact_sha256, tasks, labels, source="replay"):
    """One canary. Returns outcome promoted, rolled_back or not_promoted."""
    prior = preflight(deps)
    finished = False
    try:
        result = _run(deps, prior, run_id, version, artefact_sha256, tasks, labels, source)
        finished = True
        return result
    finally:
        if not finished:
            restore(deps, prior)


def _run(deps, prior, run_id, version, artefact_sha256, tasks, labels, source):
    start = deps.clock.now()
    write_item(deps, {"state": "canary", "run_id": run_id, "alarm_at": None,
                      "rolled_back_at": None})
    alias = deps.lambda_.get_alias(FUNCTION, ALIAS)
    deps.lambda_.update_alias(FUNCTION, ALIAS, prior["version"], {version: CANARY_WEIGHT},
                              alias["revision_id"])
    weight_set_at = deps.clock.now()
    sent = replay(deps.lambda_, tasks, source)
    _store_labels(deps, run_id, delayed_labels(sent["rows"], labels, deps.clock))
    deps.clock.sleep(ALARM_WAIT_S)

    new = [row for row in sent["rows"] if row["executed_version"] == version]
    result = {"version": version, "weight_set_at": iso(weight_set_at), "new_answers": len(new),
              "errors": sent["errors"], "unlogged": sent["unlogged"], "rows": sent["rows"],
              "alarm": None, "alarm_at": None, "rolled_back_at": None}

    if fired(deps, start):
        return _rolled_back(deps, prior, run_id, start, result)
    # Alarm history can lag behind the rollback function: its own marks count too, and they are read
    # before anything below would write the item again.
    alias = deps.lambda_.get_alias(FUNCTION, ALIAS)
    if (version not in alias["weights"]
            or deps.registry.get(ALIAS_KEY)["state"] == "rolled_back"):
        return _rolled_back(deps, prior, run_id, start, result)
    no_answer = not new or any(row["fallback"] for row in new)
    if no_answer or sent["errors"]:
        # An alarm can be late: a run with a failed invocation is never promoted.
        point_to(deps, prior, {key: prior[key] for key in ("state", "run_id")})
        return dict(result, outcome="not_promoted",
                    reason="no_model_answer" if no_answer else "invocation_errors")
    revision_id = alias["revision_id"]
    # The item is written before the alias moves, so a rollback after a dead job is right.
    try:
        write_item(deps, {"version": version, "artefact_sha256": artefact_sha256,
                          "previous_version": prior["version"],
                          "previous_artefact_sha256": prior["artefact_sha256"],
                          "state": "live", "run_id": run_id})
        deps.lambda_.update_alias(FUNCTION, ALIAS, version, {}, revision_id)
    except Conflict:
        return _rolled_back(deps, prior, run_id, start, result)
    result["full_weight_at"] = iso(deps.clock.now())
    deps.clock.sleep(RECHECK_S)
    if fired(deps, start) or deps.registry.get(ALIAS_KEY)["state"] == "rolled_back":
        return _rolled_back(deps, prior, run_id, start, result)
    return dict(result, outcome="promoted")


def _rolled_back(deps, prior, run_id, start, result):
    """Give the rollback function time, then make sure the state is rolled back."""
    waited = 0
    item = deps.registry.get(ALIAS_KEY)
    while item["state"] != "rolled_back" and waited < ROLLBACK_WAIT_S:
        deps.clock.sleep(POLL_S)
        waited += POLL_S
        item = deps.registry.get(ALIAS_KEY)
    by_function = item["state"] == "rolled_back" and item["run_id"] == run_id
    alarms = fired(deps, start)
    alarm_at = item.get("alarm_at") or (iso(alarms[0][0]) if alarms else None)
    rolled_back_at = item.get("rolled_back_at") or iso(deps.clock.now())
    point_to(deps, prior, {"state": "rolled_back", "run_id": run_id, "alarm_at": alarm_at,
                           "rolled_back_at": rolled_back_at})
    if alarm_at:
        alarm_at = iso(parse_iso(alarm_at))
    return dict(result, outcome="rolled_back", alarm=alarms[0][1] if alarms else None,
                alarm_at=alarm_at, rolled_back_at=rolled_back_at, by_function=by_function)


def _store_labels(deps, run_id, lines):
    day = iso(deps.clock.now())[:10]
    data = "".join(dumps(line) + "\n" for line in lines).encode()
    try:
        deps.store.put(deps.runs_bucket, f"labels/dt={day}/{run_id}.ndjson", data)
    except Exists:
        # A repeated release job keeps the earlier object.
        stamp = deps.clock.now().strftime("%H%M%S")
        deps.store.put(deps.runs_bucket, f"labels/dt={day}/{run_id}-{stamp}.ndjson", data)
