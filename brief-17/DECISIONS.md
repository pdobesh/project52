# Brief 17: decisions

## What the coding agent wrote

A coding agent (Claude), over several sessions: the plan details, code, tests and documents of this folder,
among them the release plan and its reader, the live suites (prompts, grading, runner, prompt selection), the
README builder, the claims file and ADR 0001.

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
- Live suites (review of 2026-12-25): a `ModelErrorException` of Bedrock (broken tool use) is stored as
  a wrong `no_answer` row with no tokens and no cost, every other call error still stops the run;
  `run_live.sh` refuses without the tag `plan-b17-v1` (fetched at run time, the checkout has no tags),
  the scoreboard also without `plan-b18-v1` and while prompt tuning is not finished.
- Masking also covers the account number written with hyphens; the gate can write its own report.
- Files of a release run in `release-log/` that are not result lines end in `.jsonl`, so that
  `pull_results.py` does not read them as result lines.

## Calibration labels (PLAN step 14a)

Checked in the code by the coding agent on 2026-12-25, not reviewed by the owner: the model, the rules,
p0 and the cascade threshold used no calibration labels, so none of the 800 outside the golden list.

- Model: `b17_train/train.py` fits on the snapshot split `train`; the snapshot has no `label_observed` for
  `calibration`, and `b17_data/taskset.py` keeps the labels of `train` and `test` only.
- Rules: fixed thresholds in `b17_rules/rules-v1.json`; no code fits them. How the values were chosen is
  stated in `b17_rules/__init__.py` and cannot be checked from code.
- p0: out-of-fold counts on `train` from the manifest (`b17_release/gate.py`, `choose_p0`).
- Cascade threshold: `p_max` of the out-of-fold predictions; `tools/score_offline.py` refuses a file whose
  task IDs are not those of `train`.

The golden gate reads calibration labels of the 200 golden IDs only (`gate.read_golden_labels`).

## What the owner reviewed or changed

- ADR 0001 is accepted, 2026-12-25 (owner question 4 is closed). Its later row on alarm data older than the
  last alias write was accepted the same day.
- Plan questions 1, 2, 5 to 8, 10 and 11 were decided on 2026-12-24 (`PLAN.md`).
- 2026-12-26: question 13 approved (`rl-ds-ci-train` reads `models/`; `rl-ds-operator` invokes
  `rl-ds-model:live`; both are in the policies), question 9 approved (the model switch is off after the first
  apply), question 12 approved (two alarms of this brief).

Nothing under "What the coding agent wrote" has been reviewed yet.

## Approved by the owner, 2026-12-27

- Question 14: cascade threshold as the 0.2 quantile of out-of-fold `p_max`; `temperature` 0 of Nova Lite.
- Question 15: the attestation of another branch is a valid bundle verified against another source ref.

## Approved by the owner, 2026-12-29

- The release plan as a whole: rules, golden gate, canary, alarm thresholds, cascade, drill sets,
  scoreboard comparison and call cap, with the pinned task sets `triage-v1` and `triage-llm-v1`.

## Prompt tuning, 2026-12-29

`prompt-04` and `prompt-05` were written after the runs of `prompt-01` to `prompt-03`, from the counts per
class on the `development` split and, for `prompt-05`, from the class means of its fields. Nothing of
the `test` split was read. Both are merged together, so `prompt-05` does not use the result of
`prompt-04`.

The runs of 2026-12-30 on the 60 `development` tasks gave `prompt-04` 39 and `prompt-05` 35 correct,
against 40 for `prompt-03`. After two iterations without improvement the rule ends tuning:
`evals/prompt-lock.json` selects `prompt-03`. The differences between `prompt-02`, `prompt-03` and
`prompt-04` are one or two tasks and are not interpreted.

## Deviation in operation, 2026-12-28

The runbook sets the model switch as `rl-ds-operator`. That role could not be used, so the owner set
`/rl/ds/model/enabled` in CloudShell under the console role: `true` for the demo (version 2 of the
parameter), `false` after it (version 3, read back). The demo ran between the two.

## Refusals and switch drill, 2026-12-30

The owner ran section 8 of the runbook in CloudShell. The first attempt of the write-once check ended in
`NoSuchBucket`: a pasted setup line had not run and the bucket name lacked the account ID. It says nothing
about the refusal and was run again. The second attempt is `results/detail/b17-conditional.txt`:
`PreconditionFailed` for the second upload, `ConditionalCheckFailedException` for the alias item. The upload
was made under `probe/` in the registry bucket, not under `models/`, which only the training role may write;
so it shows the conditional write of S3, not a refused overwrite of a released model.

The switch drill passed at its first run: the rules answered 5.5 s after the switch went off (limit 10 s, 6
calls, 0 errors), one run. The switch was read back as `true` (version 6).

## Rollback drill, offline scoreboard and cost, 2026-12-30

The owner started the drill and approved it once. All 16 runs ended where the plan expects them; the
rollback function, not the job, took back all 8 releases that raised an alarm. After it `alias#live` names
the artefact of `predictions-v1` in state `live` (`results/detail/b17-alias-after-drill.json`).

- Four of five rebuilds equal the released file. The one that differs ran on another processor family.
  The per-build record of the job is kept as `results/detail/b17-rebuild-builds.json`, an unchanged copy, so
  that the README can name the processors.
- The coding agent downloaded the release log and took the readings for the cost with the read-only identity
  `claude-ro`, with the owner's agreement, instead of `rl-ds-operator`.
- `tools/score_offline.py` and `tools/leakage.py` ran in a clone inside WSL, because they check the tag of
  the plan and Git in WSL cannot follow a worktree made by Git for Windows. The result files were copied
  unchanged.
- The first output of `tools/score_offline.py` had one `suite_id` for both task sets, so the results page
  added 1,000 and 200 tasks up in one row. The tool now names the suite after the task set and was run
  again; the counts are the same.
- On `triage-v1` 225 escalated tasks have no stored answer of Nova Lite, and the results page counted them as
  not passed. The tool now writes an arm without a score to `results/detail/`, which the page does not read;
  the README still shows its row without a count. The security review of the change found this. The
  latencies in the README are those of the last run.
- Cost: the mean billed time is that of the 800 requests of the release run (45.41 ms). Over the whole log
  group it is about 197 ms, because the slow versions of the drill wait on purpose. CloudWatch still
  reported 117,386 stored bytes for more than 4 million incoming ones, so the incoming bytes are used. Prices
  of `eu-north-1` from the AWS price list files of December 2026: S3 Standard 0.023 and CloudWatch Logs
  standard storage 0.028 USD per GB-month.

## Tag and destroy, 2026-12-31

- The tag `model-triage-clf-98b1c496240922d7` marks commit 302edae, the `git_commit` of the released manifest.
- The owner destroyed `17-serve` through `terraform.yml` (`destroy_stack = 17-serve`, GitHub run
  52931347660) and not with a local administrator profile, as the runbook had planned: the saved plan was read
  first and exactly that plan was applied, 11 resources destroyed. Brief 16 made this path and retired the
  stack, so no later run creates it again. The folder and its offline checks stay.
- The model switch was `true` until the end. It is part of the stack and went with it.
- The item `alias#live` and the buckets are not part of the stack. The item stays as it was after the drill,
  because the holdout score of Brief 18 reads it (scored later that day); the function version it names no
  longer exists.
- `tools/check_leftovers.py` ran as `claude-ro` in the agent session. Its first run, before the destroy, also
  listed the functions' log groups, the alarms and the switch, so the script does find them.

## Alternatives rejected

- A YAML library for the plan: the plan uses the JSON subset of YAML, read by the standard library.
- An interval over trial rows: the unit is the task; the code refuses anything else.
- Free-text answers from Nova Lite: one forced tool with an enum, checked in code.
- Group fingerprint, IDs and timestamp in the prompt: they could only leak or add noise.
- Tuning prompts on the `test` split, or on results of Brief 16 on it.
- Appending `llm` rows after the first commit of the predictions file: Brief 18 pins the hash of the whole
  file.

## Deviations from the brief

See the table in `docs/adr/0001-release-path.md`.
