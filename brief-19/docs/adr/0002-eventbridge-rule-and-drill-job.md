# ADR 0002: EventBridge rule and the drill job

## Status

Proposed. Date of acceptance by the owner: none. Not reviewed yet; question 6 of `PLAN.md` is open.

## Context

The monitor runs on a schedule, and a few live drills must show that the deployed function raises the
same alarms as the offline code. `docs/lab-settings.md` allows `id-token: write` only on a job that an
accepted ADR names.

## Decision

- **Schedule:** an EventBridge rule `rl-ds-monitor` with `rate(15 minutes)` and a Lambda permission limited
  to the ARN of the rule. No EventBridge Scheduler: it needs an execution role and a second
  `iam:PassRole`.
- **The only job with `id-token: write`:** job `drill` in `.github/workflows/drift-drills.yml`, which
  assumes the role `rl-ds-ci-drill`. No other job and no other workflow assumes that role.
- The workflow is started by hand from `main`. A job `prepare` checks the tag and the hashes, and a job
  `summary` reports; neither has AWS access.
- **One stream per job and per role session**, run one after another.
- The role writes `drill/` and reads and lists `monitor/`. It reads no alarm and no parameter.
- A preliminary `no_answer` row is written before the data, so that a broken job stays in the table. A
  repeat uses a new `drill_run_id`.
- Result rows go to `drill/<drill_run_id>/result/`, which the monitor role cannot read, not to a job
  artifact that expires.

## Consequences

- AWS describes scheduled rules as a legacy feature and recommends Scheduler. We accept this for a stack
  that lives for a few days.
- A full round takes hours (planning estimate, not measured).
- The workflow cannot verify the switch or the alarms; the owner supplies that evidence.
- Nothing is deployed or run yet.

## Alternatives rejected

- Invoking the function from the workflow: does not test the schedule and needs one more permission.
- S3 event trigger.
- Reading metrics with `GetMetricData`: always charged.
- One job for all streams: the waits do not fit one role session.
- A GitHub environment with an approval for every run.
