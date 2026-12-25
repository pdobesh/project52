"""Score of a task and the rule for the cut-offs. Nothing here takes a label.

Standard library only: the Lambda function `rl-ds-decide` imports this module.
A task is automated when `score >= cutoff`. Scores have 6 decimals, so a score that was written to
JSON and read back compares equal.
"""

from collections.abc import Iterable, Mapping
from decimal import ROUND_CEILING, ROUND_HALF_EVEN, Decimal

ABSTAIN = "abstain"
TARGETS = (0.20, 0.35, 0.50, 0.65, 0.80, 0.95)
LLM_CUTOFFS = (3, 2, 1, 0)
LLM_TRIALS = 4
# A task that has no usable score. It stays in n and passes no cut-off.
NO_SCORE = float("-inf")
_LABEL_FIELDS = frozenset(
    {"label_observed", "fault_class", "ambiguous", "confuser_class", "difficulty", "bayes_p"}
)
_STEP = Decimal("0.000001")


def score_task(model_row: Mapping, rules_pred: str | None) -> float:
    """`p_max + 1` when the rules name the same class as the model, else `p_max`.

    NO_SCORE when the model abstained, `p_max` is missing or not in [0, 1], or there is no answer
    of the rules at all. Rules that abstained simply do not agree.
    """
    p_max = model_row.get("p_max")
    if model_row.get("pred") in (None, ABSTAIN) or rules_pred is None:
        return NO_SCORE
    if isinstance(p_max, bool) or not isinstance(p_max, (int, float)) or not 0 <= p_max <= 1:
        return NO_SCORE
    score = Decimal(repr(p_max)).quantize(_STEP, rounding=ROUND_HALF_EVEN)
    return float(score + 1 if model_row["pred"] == rules_pred else score)


def _rows_by_task(rows: Iterable[Mapping], arm: str) -> dict[str, dict[int, Mapping]]:
    """The lines of one arm by task and trial; refuses labels, duplicates and mixed sources."""
    tasks: dict[str, dict[int, Mapping]] = {}
    sources = set()
    for row in rows:
        if _LABEL_FIELDS & row.keys():
            raise ValueError("a prediction line carries a label field")
        if row["arm"] != arm:
            continue
        trials = tasks.setdefault(row["task_id"], {})
        if row["trial_no"] in trials:
            raise ValueError(f"arm {arm}: repeated trial for task {row['task_id']}")
        trials[row["trial_no"]] = row
        sources.add((row["taskset_sha256"], row["model_id"], row["artefact_sha256"]))
    if len(sources) > 1:
        raise ValueError(f"arm {arm}: lines of more than one task set or model")
    return tasks


def model_scores(prediction_rows: Iterable[Mapping]) -> dict[str, float]:
    """Score of every task in the arm `model`; the arm `rules` must answer the same tasks."""
    rows = list(prediction_rows)
    model, rules = _rows_by_task(rows, "model"), _rows_by_task(rows, "rules")
    if model.keys() != rules.keys():
        raise ValueError("the arms model and rules do not cover the same tasks")
    if any(trials.keys() != {1} for arm in (model, rules) for trials in arm.values()):
        raise ValueError("the arms model and rules need exactly one trial per task")
    return {task: score_task(model[task][1], rules[task][1]["pred"]) for task in model}


def llm_scores(prediction_rows: Iterable[Mapping]) -> dict[str, int]:
    """How many of the samples 2 to 4 name the same class as sample 1: 0 to 3.

    `abstain` agrees with nothing, not even with another `abstain`.
    """
    scores = {}
    for task, trials in _rows_by_task(prediction_rows, "llm").items():
        if trials.keys() != set(range(1, LLM_TRIALS + 1)):
            raise ValueError(f"task {task} does not have trials 1 to {LLM_TRIALS}")
        first = trials[1]["pred"]
        scores[task] = sum(
            first != ABSTAIN and trials[number]["pred"] == first
            for number in range(2, LLM_TRIALS + 1)
        )
    return scores


def pick_cutoffs(
    golden_scores: Mapping[str, float] | Iterable[float], targets: Iterable[float] = TARGETS
) -> list[float]:
    """One cut-off per target share, strict to loose, from the scores of the golden tasks alone.

    The cut-off is the score at rank ceil(target * N) from the top: always an observed value, never
    interpolated. Every task tied with it passes. Two targets may give the same cut-off.
    """
    values = golden_scores.values() if isinstance(golden_scores, Mapping) else golden_scores
    ranked = sorted(values, reverse=True)
    shares = [Decimal(repr(target)) for target in targets]
    if not ranked:
        raise ValueError("no golden scores")
    if any(value != value for value in ranked):
        raise ValueError("a golden score is not a number")
    if not shares or shares != sorted(shares) or not 0 < shares[0] or shares[-1] > 1:
        raise ValueError("targets must rise and lie in (0, 1]")
    ranks = [int((share * len(ranked)).to_integral_value(ROUND_CEILING)) for share in shares]
    cutoffs = [ranked[rank - 1] for rank in ranks]
    if cutoffs[-1] == NO_SCORE:
        raise ValueError("too many golden tasks without a score")
    return cutoffs
