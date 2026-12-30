# Brief 17: model release path

The skeleton demo (2026-12-28, `results/detail/b17-demo.json`) and the first release on `triage-v1`
(2026-12-29) have run. The release was promoted to `live` after the golden gate and the canary on
replayed requests, with 0 errors and no alarm (`results/detail/b17-release.json`). The live scoreboard run
of the LLM arm is complete (2026-12-30, 600 of 600 calls, `results/b17-scoreboard.ndjson`); its comparison
table is not built yet. No rollback drill has happened. Four acceptance checks are met (B17-C01 CI, B17-C02
first release, B17-C04 refusals, B17-C05 switch), the other six are **not met** (`validation/claims.yaml`).
The owner's remaining steps are in
`docs/owner-runbook.md`. Result tables are written by `tools/build_readme.py`; "Not run." means that
no file under `results/` holds the measurement.

## Problem

A classifier that names the fault class of a simulated alert has to travel from a pinned data snapshot
to a served version without a step that trusts an unchecked file, and a bad release has to be stopped
or taken back in a time that was measured, not assumed.

## Decision

One release path (`docs/adr/0001-release-path.md`, accepted):

1. The `train` job builds the snapshot and the model, gates ONNX parity and pickle files, attests model
   and manifest, and stores them write-once in the registry.
2. The `release` job starts after the owner's approval in `ds-release`, verifies the attestations and
   publishes a Lambda version.
3. A golden gate, a weighted alias on replayed requests, two alarms and a rollback function decide
   whether the version stays.
4. A switch parameter and a digest check make the fixed rules answer instead of the model.

## Metric and plan

The plan is `plan/release-plan-v1.yaml`. The owner approved it on 2026-12-29; the tag `plan-b17-v1` marks it (`results/detail/b17-plan-tag.txt`).
No live call, drill or use of the protected labels may happen before the tag `plan-b17-v1`.

- Release path: for each planted fault, where the release stopped, seconds to alarm, seconds from alarm
  to alias, and replayed requests answered by the bad version. The unit is the drill run.
- Scoreboard: correct answers k of n tasks with an exact interval. Primary comparison, the only one with
  a test: model against rules on the `test` split of `triage-v1`, exact McNemar, two-sided. All other
  comparisons are descriptive.
- Nova Lite: a task is correct when at least 2 of 3 trials are correct. Intervals are over tasks, never
  over trials.
- Detectable difference (calculated, not measured; power 0.80; share of discordant tasks 0.2 to 0.4):
  4.5 to 6.0 points on 1,000 tasks and 9.5 to 13.0 points on 200 tasks. A smaller difference is not
  interpreted.
- Call cap: 1,800, prompt development, repeats and smoke calls included.

The owner approved the cascade threshold and `temperature` (plan question 14) and the form of the "other
branch" tamper case (question 15) on 2026-12-27, and two extra permissions (question 13) on 2026-12-26.

## Baseline

Majority class (most frequent observed label of `train`) and fixed rules (`b17_rules/rules-v1.json`):
one threshold on each of `x_01` to `x_06`, `abstain` when none is passed. `x_07` to `x_10` have no
stated meaning and the rules do not use them. The rules were committed before any model was trained.

### Measured baseline

Not run.

## Counts with intervals

### Release path

Not run.

### Measured rows

Not run.

### Scoreboard

Not run.

## Cost

No cost is measured. The brief planned about 0.6 USD of model calls (an estimate from third-party token
prices) with a cap of 3 USD. The measured cost per release and per idle day appears under "Measured
rows" as an estimate from measured use (`tools/cost.py`).

## Failures

The first release had no failure and no alarm. No drill has run, so there is no false alarm or wrongly
stopped release to report. Failed runs and false alarms will stay in the tables.

## What this does not show

- Requests are replayed, not real; a canary here says nothing about users or production.
- Tasks are simulated; the order of the arms depends on the published noise settings.
- The planned drill has too few runs for a rate. The split of a weighted alias is by chance.
- An attestation shows where a file was built, not that its training data was clean.
- The gate's `p0` comes from out-of-fold predictions on `train`, which has four variants per group,
  while calibration has one, so the two shares may differ.
- The "attested by another branch" case is a valid bundle verified against
  another source ref, not a bundle built on another branch.
- Offline latencies are one task at a time on one machine, without network. Cost is an estimate, not a
  bill.
- Alarm history and the clean-up of a cancelled job are assumptions: the demo did not exercise them.
- The holdout score of the released model belongs to Brief 18 and is not here yet.
- Write-once upload (probe test a3-3) is not verified: on 2026-12-28 it ran under a role that the bucket
  policy refuses, so the answer says nothing about the second write. It waits for a run as `rl-ds-operator`.
- No regulated use; synthetic data.

## Run it

Offline checks (no AWS), from the repository root in WSL:

```bash
python3.12 -m venv ~/.venvs/b17
for f in requirements requirements-jobs requirements-serve; do
  ~/.venvs/b17/bin/python -m pip install --require-hashes --no-deps -r "brief-17/$f.txt"
done
PYTHON=~/.venvs/b17/bin/python bash brief-17/ci/offline.sh
```

## AI assistance

A coding agent (Claude) wrote the plan details, code, tests and documents of this folder. What the
owner reviewed or changed is recorded in `DECISIONS.md`.
