"""Score the sealed holdout of triage-v1, once per artefact. Runs only in holdout-score.yml.

    python -m holdout.score precheck     no AWS: inputs, policy, predictions; prints how many tasks are automated
    python -m holdout.score score        the one read; needs the role rl-ds-ci-holdout

Run from brief-18/. Inputs come from the environment: ARTEFACT_SHA256, POLICY_SHA256; `score` also needs
HOLDOUT_BUCKET, RUNS_BUCKET and the GITHUB_* variables of the job.

Order of `score`: everything that can fail without a label comes first; then the item in rl-ds-holdout-reads is
written on the condition that it does not exist; only then the labels are read. A crash after the item leaves the
artefact without a score, and that is meant: the item is never changed or deleted, so there is at most one read.

What may be printed is a closed list: stage, fixed code, counts, hashes. The text of an exception never is, because
a parser quotes its input and a KeyError names the class. Exit codes: 0 done, 3 refused (already read), 4 stopped
before the read, 5 the read is spent and there is no score, 6 the score is published but not copied to S3.
"""

import base64
import hashlib
import json
import logging
import os
import re
import secrets
import sys
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from b18_certify.errors import task_errors
from b18_certify.stats import cp_bound, cp_interval
from b18_decide.canon import sha256_obj
from b18_decide.core import decide, policy_problems

BRIEF = Path(__file__).resolve().parents[1]
ROOT = BRIEF.parent
TASKSET_ID = "triage-v1"
N_TASKS = 1000
LABEL_KEY = f"labsim/{TASKSET_ID}/labels.holdout.ndjson"
READS_TABLE = "rl-ds-holdout-reads"
REGISTRY_TABLE = "rl-ds-registry"
REGION = "eu-north-1"
SCORE_NAME = "holdout-score-v1.json"
CLASSES = ("cpu_saturation", "memory_leak", "crash_loop", "error_burst", "latency_regression", "queue_lag")
MODEL_RULE = "correct when pred equals label_observed; ambiguous tasks are not treated differently"
POLICY_RULE = "wrong when pred differs from label_observed or the task is ambiguous"
HEX64 = re.compile(r"[0-9a-f]{64}")

DONE, REFUSED, STOPPED, SPENT, NOT_COPIED = 0, 3, 4, 5, 6


class Stop(Exception):
    """A planned stop. The code is a constant of this file and never holds data."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


class AlreadyRead(Exception):
    """The counter holds an item for this artefact."""


class ClaimUnclear(Exception):
    """The conditional write gave no clear answer, for example a timeout."""


@dataclass(frozen=True)
class Paths:
    policy: Path = BRIEF / "policy" / "policy-v1.json"
    predictions: Path = ROOT / "brief-17" / "handover" / "predictions-v1.ndjson"
    taskset: Path = ROOT / "brief-16" / "fixtures" / "labsim" / "v1" / TASKSET_ID


@dataclass(frozen=True)
class Context:
    """Everything the score needs except the labels. All of it is public."""

    policy: Mapping
    policy_sha256: str
    predictions_sha256: str
    labels_sha256: str
    model_id: str
    model_rows: tuple
    automated: frozenset


def need(condition: bool, code: str) -> None:
    if not condition:
        raise Stop(code)


def read_bytes(path: Path, code: str) -> bytes:
    try:
        return path.read_bytes()
    except OSError:
        raise Stop(code) from None


def precheck(artefact: str, policy_sha: str, paths: Paths, n_tasks: int = N_TASKS) -> Context:
    """Every check that needs neither AWS nor a label. Raises Stop."""
    need(bool(HEX64.fullmatch(artefact)) and bool(HEX64.fullmatch(policy_sha)), "input_not_a_hash")

    policy = json.loads(read_bytes(paths.policy, "no_policy"))
    need(not policy_problems(policy), "policy_invalid")
    need(sha256_obj(policy) == policy_sha, "policy_hash_differs")
    need(policy["artefact_sha256"] == artefact, "policy_for_another_artefact")

    manifest = json.loads(read_bytes(paths.taskset / "manifest.json", "no_taskset"))
    labels_sha = manifest.get("holdout_labels_sha256")
    need(isinstance(labels_sha, str) and bool(HEX64.fullmatch(labels_sha)), "manifest_without_holdout")
    taskset_sha = hashlib.sha256(read_bytes(paths.taskset / "SHA256SUMS", "no_taskset")).hexdigest()
    need(taskset_sha == manifest["taskset_sha256"] == policy["taskset_sha256"], "taskset_hash_differs")
    raw_tasks = read_bytes(paths.taskset / "tasks.holdout.ndjson", "no_holdout_tasks")
    pinned = {file["path"]: file["sha256"] for file in manifest["files"]}
    need(pinned.get("tasks.holdout.ndjson") == hashlib.sha256(raw_tasks).hexdigest(), "holdout_tasks_hash_differs")
    tasks = [json.loads(line) for line in raw_tasks.splitlines()]
    ids = sorted(task["task_id"] for task in tasks)
    need(len(ids) == len(set(ids)) == n_tasks, "holdout_tasks_count")

    raw = read_bytes(paths.predictions, "no_predictions")
    rows = [row for row in map(json.loads, raw.splitlines()) if row["split"] == "holdout"]
    arms = {arm: [row for row in rows if row["arm"] == arm] for arm in ("model", "rules")}
    for arm in arms.values():
        need(sorted(row["task_id"] for row in arm) == ids, "predictions_incomplete")
        need(all(row["trial_no"] == 1 for row in arm), "predictions_incomplete")
        need(all(row["taskset_sha256"] == taskset_sha for row in arm), "predictions_for_another_taskset")
        need(len({row["model_id"] for row in arm}) == 1, "predictions_from_several_models")
    need(all(row["artefact_sha256"] == artefact for row in arms["model"]), "predictions_from_another_artefact")
    need(arms["rules"][0]["model_id"] == policy["rules_id"], "predictions_with_other_rules")

    # The function that decides live also counts here. Without a certificate it escalates every task.
    model = {row["task_id"]: row for row in arms["model"]}
    rules = {row["task_id"]: row for row in arms["rules"]}
    automated = frozenset(
        task["task_id"] for task in tasks
        if decide(task, [model[task["task_id"]], rules[task["task_id"]]], policy, "certified",
                  allow_uncertified=False)["decision"] == "automate")
    return Context(policy, policy_sha, hashlib.sha256(raw).hexdigest(), labels_sha, arms["model"][0]["model_id"],
                   tuple(arms["model"]), automated)


def parse_labels(raw: bytes, ids: set) -> dict:
    """Labels by task. Any defect gives one code without a position."""
    try:
        rows = [json.loads(line) for line in raw.splitlines()]
        labels = {row["task_id"]: {key: row[key] for key in ("label_observed", "ambiguous")} for row in rows}
        good = len(rows) == len(labels) and labels.keys() == ids and all(
            label["label_observed"] in CLASSES and isinstance(label["ambiguous"], bool) for label in labels.values())
    except (ValueError, KeyError, TypeError):
        good = False
    need(good, "labels_malformed")
    return labels


def policy_block(certified: bool, x: float, delta: float, m: int, k: int) -> dict:
    """Bounds and the rule of the plan: contradicted when the exact one-sided lower bound lies above X."""
    lower = cp_bound(k, m, 1 - delta, "lower") if m else None
    upper = cp_bound(k, m, 1 - delta, "upper") if m else None
    return {
        "automated_m": m,
        "certified": certified,
        "contradicted": lower > x if m and certified else None,
        "delta": delta,
        "error_rule": POLICY_RULE,
        "errors_k": k,
        "lower_bound": round(lower, 6) if m else None,
        "upper_bound": round(upper, 6) if m else None,
        "x": x,
    }


def summarise(context: Context, labels: Mapping, run_id: str, commit: str, now: str) -> dict:
    """Two scores as totals. No split by class, score or arm: inputs are public, so a small cell names a label."""
    rows, policy = context.model_rows, context.policy
    wrong = task_errors(rows, labels, trials=1)
    correct = sum(row["pred"] == labels[row["task_id"]]["label_observed"] for row in rows)
    errors = sum(wrong[task] for task in context.automated)
    return {
        "artefact_sha256": policy["artefact_sha256"],
        "git_commit": commit,
        "holdout_labels_sha256": context.labels_sha256,
        "model": {
            "correct": correct,
            "error_rule": MODEL_RULE,
            "interval": [round(value, 6) for value in cp_interval(correct, len(rows))],
            "n": len(rows),
        },
        "n_tasks": len(rows),
        "plan_sha256": policy["plan_sha256"],
        "policy": policy_block(policy["certified"], policy["x"], policy["delta"], len(context.automated), errors),
        "policy_sha256": context.policy_sha256,
        "predictions_sha256": context.predictions_sha256,
        "run_id": run_id,
        "schema": "holdout-score/v1",
        "scored_at": now,
        "source": "measured",
        "synthetic": True,
        "taskset_id": TASKSET_ID,
        "taskset_sha256": policy["taskset_sha256"],
    }


def to_bytes(score: Mapping) -> bytes:
    return (json.dumps(score, sort_keys=True, indent=2, allow_nan=False) + "\n").encode()


@dataclass(frozen=True)
class Job:
    run_id: str
    commit: str
    github_run_id: str
    github_run_attempt: int
    now: str
    nonce: str


def rehearse(context: Context, job: Job) -> None:
    """The whole calculation on made-up labels, so that a defect shows before the read is spent."""
    made_up = b"".join(
        json.dumps({"task_id": row["task_id"], "label_observed": CLASSES[0], "ambiguous": False}).encode() + b"\n"
        for row in context.model_rows)
    ids = {row["task_id"] for row in context.model_rows}
    to_bytes(summarise(context, parse_labels(made_up, ids), job.run_id, job.commit, job.now))


def counter_item(context: Context, job: Job, version: str) -> dict:
    policy = context.policy
    return {
        "artefact_sha256": policy["artefact_sha256"],
        "claim_nonce": job.nonce,
        "claimed_at": job.now,
        "git_commit": job.commit,
        "github_run_attempt": job.github_run_attempt,
        "github_run_id": job.github_run_id,
        "holdout_labels_sha256": context.labels_sha256,
        "label_version_id": version,
        "plan_sha256": policy["plan_sha256"],
        "policy_sha256": context.policy_sha256,
        "predictions_sha256": context.predictions_sha256,
        "run_id": job.run_id,
        "taskset_id": TASKSET_ID,
        "taskset_sha256": policy["taskset_sha256"],
    }


def claim(store, item: Mapping) -> None:
    """Returns only when this run owns the one read."""
    try:
        store.claim(item)
    except ClaimUnclear:
        found = store.find_claim(item["artefact_sha256"])
        need(found is not None, "claim_unclear")
        if found.get("claim_nonce") != item["claim_nonce"]:
            raise AlreadyRead from None


def score(context: Context, store, job: Job, publish: Callable[[bytes], None], say: Callable[[str], None]) -> int:
    """The stages in their fixed order. Returns the exit code; prints through `say` only."""
    stage, spent, published = "alias", False, False
    try:
        alias = store.live_alias(context.model_id)
        need(alias.get("artefact_sha256") == context.policy["artefact_sha256"] and alias.get("state") == "live",
             "alias_points_elsewhere")

        stage = "label_object"
        version, stored_sha = store.label_metadata()
        need(bool(version) and version != "null", "label_object_without_version")
        need(stored_sha is not None, "label_object_without_checksum")
        need(stored_sha == context.labels_sha256, "label_object_hash_differs")

        stage = "rehearsal"
        rehearse(context, job)

        stage = "claim"
        claim(store, counter_item(context, job, version))
        spent = True
        say("stage=claim status=written")

        stage = "read"
        raw = store.read_labels(version)
        stage = "label_hash"
        need(hashlib.sha256(raw).hexdigest() == context.labels_sha256, "labels_hash_differs")
        stage = "labels"
        labels = parse_labels(raw, {row["task_id"] for row in context.model_rows})
        stage = "score"
        body = to_bytes(summarise(context, labels, job.run_id, job.commit, job.now))
        stage = "publish"
        publish(body)
        published = True
        say(f"stage=publish status=done sha256={hashlib.sha256(body).hexdigest()}")
        stage = "copy"
        store.put_score(job.run_id, body)
    except AlreadyRead:
        say("stage=claim status=refused code=already_read labels_read=0")
        return REFUSED
    except Exception as error:  # reduced to a constant or a type name on purpose
        code = error.code if isinstance(error, Stop) else type(error).__name__
        say(f"stage={stage} status=failed code={code} read_spent={'yes' if spent else 'no'}")
        if published:
            return NOT_COPIED
        return SPENT if spent else STOPPED
    say(f"stage=copy status=done run_id={job.run_id}")
    return DONE


class AwsStore:
    """The calls to AWS. boto3 is imported here, so tests and the required check do not need it."""

    def __init__(self, holdout_bucket: str, runs_bucket: str):
        import boto3
        from botocore.config import Config

        logging.getLogger("botocore").setLevel(logging.CRITICAL)
        self.holdout_bucket, self.runs_bucket = holdout_bucket, runs_bucket
        self.s3 = boto3.client("s3", region_name=REGION)
        self.tables = boto3.client("dynamodb", region_name=REGION)
        # A silent retry of the conditional write would be refused by its own first attempt.
        self.counter = boto3.client(
            "dynamodb", region_name=REGION, config=Config(retries={"total_max_attempts": 1}))

    def live_alias(self, model_id: str) -> dict:
        key = {"model_id": {"S": model_id}, "item_id": {"S": "alias#live"}}
        found = self.tables.get_item(TableName=REGISTRY_TABLE, Key=key, ConsistentRead=True).get("Item", {})
        return {name: value["S"] for name, value in found.items() if "S" in value}

    def label_metadata(self) -> tuple:
        """Version and stored SHA-256 of the label object, without its content."""
        head = self.s3.head_object(Bucket=self.holdout_bucket, Key=LABEL_KEY, ChecksumMode="ENABLED")
        checksum = head.get("ChecksumSHA256")
        # A multipart upload stores a hash of hashes, "<base64>-<parts>": of no use here.
        whole = checksum is not None and "-" not in checksum
        return head.get("VersionId"), base64.b64decode(checksum).hex() if whole else None

    def claim(self, item: Mapping) -> None:
        from botocore.exceptions import BotoCoreError, ClientError

        typed = {name: {"N": str(value)} if isinstance(value, int) else {"S": value} for name, value in item.items()}
        try:
            self.counter.put_item(TableName=READS_TABLE, Item=typed,
                                  ConditionExpression="attribute_not_exists(artefact_sha256)")
        except ClientError as error:
            if error.response["Error"]["Code"] == "ConditionalCheckFailedException":
                raise AlreadyRead from None
            raise ClaimUnclear from None
        except BotoCoreError:
            raise ClaimUnclear from None

    def find_claim(self, artefact: str) -> dict | None:
        key = {"artefact_sha256": {"S": artefact}}
        found = self.tables.get_item(TableName=READS_TABLE, Key=key, ConsistentRead=True).get("Item")
        return None if found is None else {name: value["S"] for name, value in found.items() if "S" in value}

    def read_labels(self, version: str) -> bytes:
        return self.s3.get_object(Bucket=self.holdout_bucket, Key=LABEL_KEY, VersionId=version)["Body"].read()

    def put_score(self, run_id: str, body: bytes) -> None:
        self.s3.put_object(Bucket=self.runs_bucket, Key=f"holdout-scores/{run_id}/{SCORE_NAME}", Body=body,
                           ContentType="application/json", IfNoneMatch="*")


def say(line: str) -> None:
    print(f"holdout: {line}", flush=True)


def publish_in_summary(body: bytes) -> None:
    """The exact file in the log and the job summary: counts only, and kept when the copy to S3 fails."""
    text = body.decode()
    print(text, end="", flush=True)
    with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8", newline="\n") as file:
        file.write(f"SHA-256 of `{SCORE_NAME}`: `{hashlib.sha256(body).hexdigest()}`\n\n```json\n{text}```\n")


def run(mode: str, env: Mapping, paths: Paths, n_tasks: int = N_TASKS, open_store=AwsStore) -> int:
    try:
        need(mode in ("precheck", "score"), "unknown_mode")
        context = precheck(env.get("ARTEFACT_SHA256", ""), env.get("POLICY_SHA256", ""), paths, n_tasks)
        say(f"stage=precheck status=done automated_m={len(context.automated)} n={len(context.model_rows)} "
            f"certified={'yes' if context.policy['certified'] else 'no'}")
        if mode == "precheck":
            return DONE
        need(env.get("GITHUB_REF") == "refs/heads/main", "not_main")
        need(bool(env.get("GITHUB_STEP_SUMMARY")), "no_job_summary")
        now = datetime.now(UTC)
        job = Job(f"b18-{now:%Y%m%dT%H%M%SZ}-{secrets.token_hex(4)}", env["GITHUB_SHA"], env["GITHUB_RUN_ID"],
                  int(env["GITHUB_RUN_ATTEMPT"]), f"{now:%Y-%m-%dT%H:%M:%SZ}", secrets.token_hex(16))
        store = open_store(env["HOLDOUT_BUCKET"], env["RUNS_BUCKET"])
    except Exception as error:
        code = error.code if isinstance(error, Stop) else type(error).__name__
        say(f"stage=precheck status=failed code={code} read_spent=no")
        return STOPPED
    return score(context, store, job, publish_in_summary, say)


if __name__ == "__main__":
    sys.exit(run(sys.argv[1] if len(sys.argv) == 2 else "", os.environ, Paths()))
