"""The decision rule: a pure function without a clock, a network or a file.

The checks run from top to bottom and the first one that applies gives the reason. Everything that is
missing, unknown or different from the policy means "escalate". The certificate must count automated
tasks with this same function, or it describes another rule.
"""
import math
import re

from b18_certify.score import score_task

from .canon import sha256_obj

POLICY_SCHEMA = "b18-policy/v1"
POLICY_FIELDS = (
    "schema", "certified", "cutoff", "x", "delta",
    "taskset_sha256", "artefact_sha256", "plan_sha256", "rules_id",
)
MODES = ("certified", "escalate_all")
_HEX64 = re.compile(r"[0-9a-f]{64}")


def _number(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _hash(value) -> bool:
    return isinstance(value, str) and _HEX64.fullmatch(value) is not None


def policy_problems(policy) -> list[str]:
    """Names of the fields that make a policy unusable. Empty means usable."""
    if not isinstance(policy, dict):
        return ["policy"]
    bad = [f for f in POLICY_FIELDS if f not in policy]
    if bad:
        return bad
    if policy["schema"] != POLICY_SCHEMA:
        bad.append("schema")
    if not isinstance(policy["certified"], bool):
        bad.append("certified")
    if not (policy["cutoff"] is None or _number(policy["cutoff"])):
        bad.append("cutoff")
    elif policy["certified"] is True and policy["cutoff"] is None:
        bad.append("cutoff")
    bad += [f for f in ("x", "delta") if not (_number(policy[f]) and 0 < policy[f] < 1)]
    bad += [f for f in ("taskset_sha256", "artefact_sha256", "plan_sha256") if not _hash(policy[f])]
    if not (isinstance(policy["rules_id"], str) and policy["rules_id"]):
        bad.append("rules_id")
    return bad


def _checks(task_row, rows, policy, mode, allow_uncertified):
    """Returns (automate, reason, score)."""
    if policy_problems(policy):
        return False, "policy_invalid", None
    if mode is None:
        return False, "mode_unreadable", None
    if mode == "escalate_all":
        return False, "mode_escalate_all", None
    if mode != "certified":
        return False, "mode_invalid", None
    if policy["cutoff"] is None or not (policy["certified"] or allow_uncertified):
        return False, "nothing_certified", None

    model = [r for r in rows if r.get("arm") == "model"]
    rules = [r for r in rows if r.get("arm") == "rules"]
    if not model:
        return False, "model_prediction_missing", None
    if not rules:
        return False, "rules_prediction_missing", None
    used = model + rules
    if len(used) != 2 or any(
        r.get("trial_no") != 1 or r.get("task_id") != task_row["task_id"] for r in used
    ):
        return False, "prediction_inconsistent", None
    model, rules = used
    if model.get("artefact_sha256") != policy["artefact_sha256"]:
        return False, "model_digest_mismatch", None
    if any(r.get("taskset_sha256") != policy["taskset_sha256"] for r in used):
        return False, "taskset_mismatch", None
    if rules.get("model_id") != policy["rules_id"]:
        return False, "rules_mismatch", None
    if not isinstance(model.get("pred"), str) or not isinstance(rules.get("pred"), str):
        return False, "prediction_inconsistent", None
    if model["pred"] == "abstain":
        return False, "model_abstained", None
    if not _number(model.get("p_max")) or not 0 <= model["p_max"] <= 1:
        return False, "score_invalid", None

    score = float(score_task(model, rules["pred"]))
    if score < policy["cutoff"]:
        return False, "score_below_cutoff", score
    return True, "score_passed" if policy["certified"] else "score_passed_uncertified", score


def decide(task_row, prediction_rows, policy, mode, *, allow_uncertified=True) -> dict:
    """One task and its predictions in, one decision out.

    mode is the value of /rl/ds/cascade/mode, or None when it could not be read. A policy with
    certified = false and a cut-off is the uncertified policy of the drill: it automates and says so
    in `certified`. The handler passes allow_uncertified=False for every request outside the drill.
    """
    rows = list(prediction_rows)
    automate, reason, score = _checks(task_row, rows, policy, mode, allow_uncertified)
    model = next((r for r in rows if r.get("arm") == "model"), {})
    known = policy if isinstance(policy, dict) else {}
    return {
        "task_id": task_row["task_id"],
        "decision": "automate" if automate else "escalate",
        "answer": model["pred"] if automate else None,
        "score": score,
        "reason": reason,
        "certified": automate and policy["certified"],
        "policy_sha256": sha256_obj(policy) if isinstance(policy, dict) else None,
        "plan_sha256": known.get("plan_sha256"),
        "taskset_sha256": known.get("taskset_sha256"),
        "artefact_sha256": model.get("artefact_sha256"),
        "policy_artefact_sha256": known.get("artefact_sha256"),
    }
