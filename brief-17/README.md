# Brief 17: model release path

The release path has run end to end: the skeleton demo (2026-12-28, `results/detail/b17-demo.json`), the
first release on `triage-v1` (2026-12-29, `results/detail/b17-release.json`), and the rollback drill with 16
planned releases (2026-12-30, `results/b17-drill.ndjson`). In the drill all 12 planted bad releases were
stopped or rolled back and all 4 good ones went through. The released model answers more test tasks
correctly than the fixed rules; the cascade with Nova Lite does not show a gain over the model alone.

All ten acceptance checks are met (`validation/claims.yaml`). The stack `17-serve` was destroyed on
2026-12-31; `results/detail/b17-leftovers.txt` lists what is left: objects in the two shared buckets and
11 registry items. `alias#live` stayed for the holdout score of Brief 18, which has run. The steps of the
owner are in `docs/owner-runbook.md`. Result tables are written by `tools/build_readme.py`; "Not run." means
that no file under `results/` holds the measurement.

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

- Task set `2229f9a450a46775`: the rules fail on 98 of 200 test tasks (wrong or abstain; source `measured`, `cp_interval` 0.419 to 0.561).
- Task set `2f2106b38761829d`: the rules fail on 486 of 1000 test tasks (wrong or abstain; source `measured`, `cp_interval` 0.455 to 0.517).

## Counts with intervals

### Release path

|Planted fault|Runs|Stopped at the gate|Rolled back by an alarm|Not stopped|Seconds to alarm (median, range)|Seconds from alarm to alias|Replayed requests answered by the bad version|
|---|---|---|---|---|---|---|---|
|silently worse|4|4|0|0|none|none|0|
|slow|4|0|4|0|86 (61 to 105)|4.26261 (4.1068 to 4.3854)|92|
|fails on unknown service|4|0|4|0|163.5 (126 to 168)|3.76961 (3.59489 to 3.86846)|239|

Source `measured`. Requests are replayed, not real. Twelve drills are too few for a rate: 12 of 12 stopped still allows a miss in about 1 release of 5.

### Measured rows

- Time from approval to full weight: 416 s (measured).
- Rebuilds equal: 4 of 5. Measured, `cp_interval` 0.284 to 0.995.
- Good releases wrongly stopped: 0 of 4. Measured, `cp_interval` 0.000 to 0.602.
- Cost per release and per idle day: 0.000765 USD and 0.007322 USD (estimate from measured use).

### Scoreboard

Task set triage-llm-v1, source `measured`, interval `cp_interval`.

|Arm|Correct k of n|Exact interval|Paired difference to rules|Escalated|Wrong among non-escalated|USD per 1,000|p95 ms|
|---|---|---|---|---|---|---|---|
|majority|64 of 200|0.256 to 0.389|-38 of 200 (31 better, 69 worse), 95 % t interval -28.5 to -9.5 points|none|136 of 200 (`cp_interval` 0.611 to 0.744)|0.0000|0|
|rules|102 of 200|0.439 to 0.581|reference|none|98 of 200 (`cp_interval` 0.419 to 0.561)|0.0000|0.004|
|model|153 of 200|0.700 to 0.822|+51 of 200 (59 better, 8 worse), 95 % t interval +18.2 to +32.8 points|none|47 of 200 (`cp_interval` 0.178 to 0.300)|0.0000|0.117|
|llm|124 of 200|0.549 to 0.688|+22 of 200 (29 better, 7 worse), 95 % t interval +5.3 to +16.7 points|none|76 of 200 (`cp_interval` 0.312 to 0.451)|0.1658|376|
|cascade|149 of 200|0.679 to 0.804|+47 of 200 (53 better, 6 worse), 95 % t interval +16.7 to +30.3 points|50 of 200|19 of 150 (`cp_interval` 0.078 to 0.191)|0.0413|903.031|

llm: USD per 1,000 tasks is for 3 calls per task; for one call it is 0.0553.

Sensitivity table (pre-specified): mean per task instead of the majority of the trials.

|Arm|Tasks|Correct, mean per task|Paired difference to rules, mean per task|Sign-flip p (exact, two-sided)|
|---|---|---|---|---|
|llm|200|124.33 of 200|+22.33 of 200, 95 % t interval +5.5 to +16.8 points|0.000117|

Random deferral at the same escalation rate, mean of 1000 draws: 145.9 of 200 correct.

Task set triage-v1, source `measured`, interval `cp_interval`.

|Arm|Correct k of n|Exact interval|Paired difference to rules|Escalated|Wrong among non-escalated|USD per 1,000|p95 ms|
|---|---|---|---|---|---|---|---|
|majority|293 of 1000|0.265 to 0.322|-221 of 1000 (149 better, 370 worse), 95 % t interval -26.4 to -17.8 points|none|707 of 1000 (`cp_interval` 0.678 to 0.735)|0.0000|0.001|
|rules|514 of 1000|0.483 to 0.545|reference|none|486 of 1000 (`cp_interval` 0.455 to 0.517)|0.0000|0.004|
|model|703 of 1000|0.674 to 0.731|+189 of 1000 (245 better, 56 worse), 95 % t interval +15.7 to +22.1 points, exact McNemar p = 2.39e-29|none|297 of 1000 (`cp_interval` 0.269 to 0.326)|0.0000|0.118|
|cascade|no LLM answers|no LLM answers|no LLM answers|225 of 1000|170 of 775 (`cp_interval` 0.191 to 0.250)|no LLM answers|no LLM answers|

Tasks are simulated; the order of the arms depends on the published noise settings. LLM rows rest on 200 tasks.

Leakage drill, one model (`hgb {"learning_rate": 0.1, "max_leaf_nodes": 31}`), source `measured`, interval `cp_interval`.

|Held out by|Correct k of n|Exact interval|
|---|---|---|
|random folds|2742 of 3000|0.903 to 0.924|
|group folds|2135 of 3000|0.695 to 0.728|
|fresh groups|677 of 1000|0.647 to 0.706|

Tasks of one group are not independent, so these intervals are narrower than they should be.

## Cost

The cost per release and per idle day is under "Measured rows", the cost of the model calls in the
scoreboard. All are estimates from measured use and list prices, not a bill. The inputs are in
`results/detail/b17-cost.json` (`tools/cost.py`):

- The billed time is the mean over the requests of the release run only. The drill is left out, because
  its slow versions wait on purpose.
- The stored bytes were read after the drill, so they include the packages of its 16 releases.
- The log bytes are the incoming bytes that CloudWatch counted; the stored size it reports lags behind.
- Not included: log ingestion, requests to S3 and DynamoDB, and GitHub Actions.
- The cost per idle day is that of the time with the stack. Since the destroy only stored data costs.

The brief planned about 0.6 USD of model calls (an estimate from third-party token prices) with a cap of
3 USD.

## Failures

- **One rebuild of five is not equal.** Five jobs built the released model again. Four gave the same file as
  the release, byte for byte; the fifth gave another file and another canonical hash
  (`results/detail/b17-rebuild-builds.json`). The four ran on Intel processors, the fifth on an AMD EPYC.
  That the processor is the cause is an assumption: there is one such build. The release path does not
  rely on a rebuild; it serves the attested file with the digest of the manifest.
- **A rollback by alarm is not free.** Until the alarm fired, the bad versions had answered the replayed
  requests counted in the last column of the release table. Most of the time passes before the alarm, not
  between the alarm and the alias.
- The drill had no false alarm, no wrongly stopped good release and no run that had to be repeated.
- The first attempt of the write-once check failed for a reason of its own, an incomplete bucket name, and
  was run again (`DECISIONS.md`).

## What this does not show

- Requests are replayed, not real; a canary here says nothing about users or production.
- Tasks are simulated; the order of the arms depends on the published noise settings.
- The drill has too few runs for a rate. The split of a weighted alias is by chance.
- The drill plants three faults that the gate or the alarms were built for. It says nothing about a fault
  that neither of them looks for.
- An attestation shows where a file was built, not that its training data was clean.
- The gate's `p0` comes from out-of-fold predictions on `train`, which has four variants per group,
  while calibration has one, so the two shares may differ.
- The "attested by another branch" case is a valid bundle verified against
  another source ref, not a bundle built on another branch.
- Offline latencies are one task at a time on one machine, without network. Cost is an estimate, not a
  bill.
- The clean-up of a cancelled job is an assumption: no run was cancelled.
- On `triage-v1` the cascade has no score: only the 200 tasks of `triage-llm-v1` have stored answers of
  Nova Lite. There the cascade and the model differ by less than the detectable difference, so the
  difference is not interpreted.
- The holdout score of the released model was measured by Brief 18, in one read on 2026-12-31: 738 of 1,000
  tasks correct, exact 95 % interval 0.710 to 0.765 (`brief-18/results/holdout-score-v1.json`, source
  measured, synthetic tasks). The rules were not scored there, so it does not show a gain over them.
- The write-once rule was checked live with one object under `probe/` of the registry bucket
  (`results/detail/b17-conditional.txt`), not with an overwrite of a released model. The probe test a3-3,
  which failed on 2026-12-28 because of its role, was not repeated.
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
