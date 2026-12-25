# Brief 17: decisions

## What the coding agent wrote

The release plan and its reader, the live suites (prompts, grading, runner, prompt selection), the
README builder, the claims file, ADR 0001 (proposed) and their tests. Other parts of the folder are
recorded by those who wrote them.

The entry points of the jobs of `model-release.yml` (`b17_release/jobs.py`, `b17_train/jobs.py`), the
golden list draw and the offline tamper tests. Choices made there that the plan does not fix:

- The golden list is written in sorted order.
- The replay uses the first 600 `test` tasks by `task_id`.
- A silently worse model shuffles `label_observed` among all train rows; a good drill model keeps 95 % of
  the groups, rounded down.
- A new credential in the drill comes from `tools/oidc_env.sh`, run again before each run.
- `tools/write_drill_results.py` turns a downloaded release log into the drill result files. Replayed
  requests answered by the bad version are counted answers; failed invocations are not counted.
- Offline scoreboard: the cascade threshold is the value at position floor(quantile * n) of the sorted
  out-of-fold `p_max`; an escalated task carries the cost and the added latency of all three stored calls.
- Leakage drill: gradient boosting with fixed parameters (learning rate 0.1, 31 leaf nodes).
- Cost: billed duration, stored bytes and the storage and log prices are measured or looked up by the
  owner and given to `tools/cost.py`.
- Files of a release run in `release-log/` that are not result lines end in `.jsonl`, so that
  `pull_results.py` does not read them as result lines.

## What the owner reviewed or changed

Nothing of the list above has been reviewed yet.

## Open proposals, not approved

- Question 14: cascade threshold as a quantile of out-of-fold `p_max`; `temperature` of Nova Lite.
- Question 15: the attestation of another branch is a valid bundle verified against another source ref.

## Alternatives rejected

- A YAML library for the plan: the plan uses the JSON subset of YAML, read by the standard library.
- An interval over trial rows: the unit is the task; the code refuses anything else.
- Free-text answers from Nova Lite: one forced tool with an enum, checked in code.
- Group fingerprint, IDs and timestamp in the prompt: they could only leak or add noise.
- Tuning prompts on the `test` split, or on results of Brief 16 on it.

## Deviations from the brief

See the table in `docs/adr/0001-release-path.md`.
