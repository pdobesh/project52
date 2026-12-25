# ADR 0003: Names and fields of Brief 18 that are not in `ds-interfaces-v1.md`

- Status: **Proposed**
- Accepted by, date: not yet

## Context

`ds-interfaces-v1.md` says that a name which is not in that file is a proposal until the owner approves it. Open
question 9 of `PLAN.md` asks for a record of those names.

The question is partly out of date. Version 1.2 of the interfaces **does** have: `policy_sha256` (section 6),
`certificate-v1.json` and `holdout-score-v1.json` (section 2, by name, not their fields), the mode values `certified` and
`escalate_all` (section 3), the tables `rl-ds-holdout-reads` and `rl-ds-escalations` (names only), the alarm
`rl-ds-decide-audit`, the S3 prefixes and the label object key. These are not listed below. `CLAUDE.md` says that a
switch is `true` or off; the shared interfaces define this parameter otherwise, and the code follows the interfaces.

## Decision

Keep the names below as proposals and offer them to the Brief 16 session for the next version of the interfaces. "Place
to change" is relative to `brief-18/`. Where more than one place holds a name, all are given. Tests and golden files
change with them. A name that the tagged plan holds (suites, modes, drill terms) is changed only with a new plan
version.

### Metric, events and environment

|Name|Why|Place to change|
|---|---|---|
|Metric `AuditCusum` in `RL/DS`, no dimensions, written as an embedded-metric log line with `run_id`, `status`, `last_seq`, `alarm_seq`|The alarm needs a metric; the role has no `PutMetricData`|`b18_audit/handler.py` (`METRIC`) **and** `infra/18-decide/tables.tf` (`metric_name`)|
|Event of `rl-ds-decide`: `run_id`, `batch_no`, `source` (`replay`, `drill`), `items[]` of `seq_no`, `task`, `predictions`|A closed shape, so that no label can come in|`b18_decide/handler.py`, `check_event`|
|Answer: `run_id`, `batch_no`, `repeated`, `decisions[]`|The caller sees a repeated batch|`b18_decide/handler.py`, `_answer`, `OUTPUT_FIELDS`|
|`RUNS_BUCKET`, `ESCALATIONS_TABLE`, `MODE_PARAMETER`|Functions find resources by name|`infra/18-decide/functions.tf` and the two `handler.py`|
|`ARTEFACT_SHA256`, `POLICY_SHA256`, `HOLDOUT_BUCKET`; workflow inputs `mode` (`claims`, `score`), `artefact_sha256`, `policy_sha256`|Inputs of the one scoring job|`handover/holdout-score.yml` and `holdout/score.py`|

### Tables and object keys

|Name|Why|Place to change|
|---|---|---|
|Sort key `item_id` of `rl-ds-registry`|The interfaces give the values (`alias#live`), not the attribute name. Not verified against `16-base`|`holdout/score.py`, `live_alias`|
|Key `artefact_sha256` of `rl-ds-holdout-reads`|One read per artefact|`infra/18-decide/tables.tf` and `holdout/score.py`|
|Attributes `claim_nonce`, `claimed_at`, `git_commit`, `github_run_attempt`, `github_run_id`, `holdout_labels_sha256`, `label_version_id`, `plan_sha256`, `policy_sha256`, `predictions_sha256`, `run_id`, `taskset_id`, `taskset_sha256`|Custody of the read|`holdout/score.py`, `counter_item`|
|Keys `run_id`, `task_id` of `rl-ds-escalations`|The drill repeats tasks between streams|`infra/18-decide/tables.tf`|
|Attributes `reason`, `source`, `score`, `seq_no`, `policy_sha256`, `artefact_sha256`, `status`, `record_key`, `created_at`, `model_pred`, `rules_pred`|The queue for a person|`b18_decide/handler.py`, `QUEUE_FIELDS`, `_queue`|
|`decisions/dt=<day>/<run_id>-<batch_no>.ndjson`|A retry keeps the key|`b18_decide/handler.py`, `record_key`; read by `b18_audit/handler.py` (`_KEY`) and `ops/replay.py`|
|`audit/<run_id>/state-<NNNN>.json` and the fields of the state (`status`, `reason`, `last_seq`, `chart`, `alarm_seq`, `automated`, `automated_after_alarm`, `prefix_sha256`, `state_no`, `written_at`, `mode_set_at`, ...)|Written once each, so that two runs cannot overwrite|`b18_audit/handler.py`, `_save`; `b18_audit/streams.py`, `open_state`|
|`holdout-scores/<run_id>/holdout-score-v1.json`|One object per run|`holdout/score.py`, `put_score`|

### Schemas and their fields

|Name|Why|Place to change|
|---|---|---|
|`decision-record/v1` with all its fields; modes `unreadable`, `invalid` in a record|Every decision is traceable (B18-C5)|`b18_decide/handler.py`, `_decide_all`, and `policy/decision-record-v1.schema.json`|
|Reason codes: `policy_invalid`, `mode_unreadable`, `mode_escalate_all`, `mode_invalid`, `nothing_certified`, `model_prediction_missing`, `rules_prediction_missing`, `prediction_inconsistent`, `model_digest_mismatch`, `taskset_mismatch`, `rules_mismatch`, `model_abstained`, `score_invalid`, `score_below_cutoff`, `score_passed`, `score_passed_uncertified`|Says why a task went to a person; the last one marks the uncertified drill policy|`b18_decide/core.py`, `_checks`|
|`b18-policy/v1`: `certified`, `cutoff`, `x`, `delta`, `rules_id`|The whole decision rule under one hash|`b18_decide/core.py`, `POLICY_FIELDS`, and `policy/policy-v1.schema.json`|
|`b18-cutoffs/v1` in `policy/cutoffs-v1.json`|Cut-offs committed before the labels|`b18_certify/run.py`, `cutoff_document`|
|`b18-certificate/v1`: the leg fields|Counts and bounds without tasks|`b18_certify/run.py`, `build`; LLM leg `b18_certify/llm.py`, `llm_leg`|
|`holdout-score/v1`: its fields|Totals only|`holdout/score.py`, `summarise`|
|`b18-calibration-report/v1` in `results/detail/calibration-report-v1.json`|Description of the model|`b18_certify/report.py`|
|`b18-drill-offline/v1`, `b18-drill-detail/v1`|What `eval-result-v1` has no field for|`ops/replay.py`, `run`, `report`|
|Audit label line: `seq_no`, `stream_key`, `task_id`, `label_observed`, `ambiguous`|Only `rl-ds-audit` gets it|`b18_audit/streams.py`, `audit_labels`|
|`b18-llm-config/v1`, the tool `report_fault`|Hashed request of the LLM leg|`evals/llm-config-v1.json`; `b18_live/request.py`, `TOOL`|
|`b18-sim-calibrations/v1`, `analysis-plan/v1`, `b18-claims/v1` (`id`, `status`, `open`)|Committed inputs of tables and claims|`sim/run.py`; `plan/analysis-plan-v1.yaml`; `validation/claims.yaml`|

### Suites, arms and files

|Name|Why|Place to change|
|---|---|---|
|`suite_id` `b18-certificate`|Result lines of the certificate|`b18_certify/run.py`, `SUITE`|
|`suite_id` `b18-drill`|Result lines of the drill|`ops/replay.py`, `SUITE`|
|Suite `smoke` (`b18-smoke`)|Technical check before the measured run|`evals/llm-config-v1.json`, `b18_live/run.py` (`SUITES`), `tools/readme_tables.py`, the plan|
|Arms `policy`, `random_deferral`, `naive`; `config_hash` = `policy_sha256` in the lines of `policy` and of the drill|Compare on the same tasks|`b18_certify/run.py`, `build`; `ops/replay.py`, `report`|
|Arms `drill`, `control`; `task_id` = stream ID in drill lines|The unit of the drill is the stream|`b18_audit/streams.py`, `drill_manifest`; `ops/replay.py`, `report`|
|Seed purposes `b18-stream-order`, `b18-stream-kind`, `b18-audit`, `b18-random-deferral`; stream IDs from `b18-stream/<index>`; family `report` with `b18-calibration`; key `b18-chart-table`|Seeded order without a global seed|`b18_audit/streams.py`; `b18_certify/run.py`, `report.py`; `tools/readme_tables.py`|
|`results/detail/b18-budget.json` (`calls`, `read_at`)|Evidence of B18-C8|`ops/read_budget.py`, `OUT`; read by `tools/readme_tables.py`, `BUDGET`|
|Key `budget_id` = `brief-18` and attribute `calls` of `rl-ds-budget`|The counter of the calls; the item is written by the queue of Brief 16|`ops/read_budget.py`, `KEY`|
|`b18-holdout-custody/v1` in `results/detail/holdout-custody-v1.json`|Evidence of B18-C4|`holdout/custody.py`|
|`b18-digest-check/v1` in `results/detail/b18-digest-check.json`|Evidence of B18-C7|`ops/replay.py`, `digest_report`|

The probe bucket `rl-ds-probe-b18-<account>-eu-north-1` follows the pattern of the probe resources in section 3; the
name `b18` itself is a decision of the owner (open question 16).

## Rejected

- Renaming to the `true` or off form of a switch: the shared interfaces already define the two mode values.
- Adding the names to `ds-interfaces-v1.md` from this brief: Brief 16 owns that file.
