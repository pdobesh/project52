"""Release job (plan steps 8, 10, 13, 14). The workflow supplies clients and inputs.

build(artefact_sha256) returns the bytes of the release zip for a verified artefact
(b17_release.package). Verification (verify.verify_release) happens inside build's caller,
before this module is used.
"""
from b17_data.canonical import dumps
from b17_rules import rules_sha256

from . import canary, gate
from .common import (ALIAS, ALIAS_KEY, FUNCTION, MODEL_ID, Exists, ReleaseError, iso,
                     parse_iso, sha256_hex)
from .replay import replay

FIRST_VERSION = "1"  # rules only, created by Terraform
MAX_DIRECT_ZIP = 50 * 1024 * 1024


def put_once(deps, bucket, key, data):
    try:
        deps.store.put(bucket, key, data)
    except Exists:
        pass  # same content: keys carry a hash or a run id


def check_size(data):
    """publish sends the zip in the UpdateFunctionCode request itself, which Lambda limits."""
    if len(data) > MAX_DIRECT_ZIP:
        raise ReleaseError(f"the release package has {len(data)} bytes, more than the "
                           f"{MAX_DIRECT_ZIP} of a direct upload to Lambda")


def publish(deps, data, registry_bucket, model_id=MODEL_ID):
    """Store the zip under releases/, load it into Lambda and publish a version."""
    check_size(data)
    package_sha256 = sha256_hex(data)
    put_once(deps, registry_bucket, f"releases/{model_id}/{package_sha256}/package.zip", data)
    deps.lambda_.update_code(FUNCTION, data)
    version = deps.lambda_.publish_version(FUNCTION)
    if deps.lambda_.code_sha256(FUNCTION, version) != package_sha256:
        raise ReleaseError("published code does not match the package")
    return version, package_sha256


def evidence_id(artefact_sha256, model_id=MODEL_ID):
    return f"ev:model:{model_id}@{artefact_sha256[:16]}"


def log_json(deps, run_id, name, record):
    put_once(deps, deps.runs_bucket, f"release-log/{run_id}/{name}", dumps(record).encode())


def log_rows(deps, run_id, rows):
    # .jsonl: pull_results.py of Brief 16 reads every .ndjson as result lines and would refuse these.
    data = "".join(dumps(row) + "\n" for row in rows).encode()
    put_once(deps, deps.runs_bucket, f"release-log/{run_id}/inference-log.jsonl", data)


def approved_manifest(deps, registry_bucket, read_json):
    """Manifest of the artefact in alias#live, or None (rules or stub model)."""
    item = deps.registry.get(ALIAS_KEY)
    version_item = item and deps.registry.get(f"version#{item['artefact_sha256']}")
    if not version_item:
        return None
    return read_json(registry_bucket, version_item["manifest_key"])


def release(deps, run_id, manifest, build, golden_tasks, golden_labels, replay_tasks,
            replay_labels, registry_bucket, read_json, started=None):
    """started: when the job began after the approval; default now."""
    started = started or deps.clock.now()
    artefact = manifest["artefact_sha256"]
    prior = canary.preflight(deps)
    p0, p0_source = gate.choose_p0(manifest, approved_manifest(deps, registry_bucket, read_json))
    version, package_sha256 = publish(deps, build(artefact), registry_bucket)
    record = {"run_id": run_id, "started_at": iso(started), "version": version,
              "package_sha256": package_sha256, "artefact_sha256": artefact,
              "previous_version": prior["version"],
              "previous_artefact_sha256": prior["artefact_sha256"], "p0_source": p0_source,
              "evidence": evidence_id(artefact)}
    if version == prior["version"]:
        # Lambda publishes no new version for unchanged code, and an alias cannot weight its own
        # version: this package is live already, a repeated job only has the hand-over left.
        record["outcome"] = "already_live"
        log_json(deps, run_id, "release.json", record)
        return record
    record["gate"] = gate.evaluate(deps.lambda_, version, artefact, golden_tasks,
                                   golden_labels, p0)
    if not record["gate"]["passed"]:
        record["outcome"] = "gate_rejected"
        log_json(deps, run_id, "release.json", record)
        return record
    result = canary.run(deps, run_id, version, artefact, replay_tasks, replay_labels)
    log_rows(deps, run_id, result.pop("rows"))
    record.update(result)
    if "full_weight_at" in record:
        full = parse_iso(record["full_weight_at"])
        record["approval_to_full_weight_s"] = (full - parse_iso(record["started_at"])).total_seconds()
    log_json(deps, run_id, "release.json", record)
    return record


def demo(deps, run_id, artefact_sha256, build, tasks, registry_bucket):
    """Skeleton demo (step 10): publish, 10 requests through live, back to version 1."""
    version, package_sha256 = publish(deps, build(artefact_sha256), registry_bucket)
    rules = rules_sha256()
    item = {"version": version, "artefact_sha256": artefact_sha256,
            "previous_version": FIRST_VERSION, "previous_artefact_sha256": rules,
            "state": "live", "run_id": run_id, "alarm_at": None, "rolled_back_at": None}
    canary.write_item(deps, item)
    home = dict(item, version=FIRST_VERSION, artefact_sha256=rules, previous_version=None,
                previous_artefact_sha256=None, model_id=MODEL_ID)
    try:
        alias = deps.lambda_.get_alias(FUNCTION, ALIAS)
        deps.lambda_.update_alias(FUNCTION, ALIAS, version, {}, alias["revision_id"])
        sent = replay(deps.lambda_, tasks[:10])
    finally:
        canary.point_to(deps, home, {"state": "live", "run_id": run_id})
    log_rows(deps, run_id, sent["rows"])
    answered = [r for r in sent["rows"]
                if r["executed_version"] == version and not r["fallback"]]
    record = {"run_id": run_id, "version": version, "package_sha256": package_sha256,
              "artefact_sha256": artefact_sha256, "requests": len(tasks[:10]),
              "answered": len(answered), "errors": sent["errors"],
              "inference_log_keys": sent["log_keys"], "evidence": evidence_id(artefact_sha256)}
    log_json(deps, run_id, "release.json", record)
    if len(answered) != len(tasks[:10]):
        raise ReleaseError("demo requests were not all answered by the new model")
    if len(sent["log_keys"]) != len(tasks[:10]):
        raise ReleaseError("demo requests did not all write an inference log")
    return record
