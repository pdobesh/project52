# Brief 19: Drift drills with a false-alarm budget

Read `CLAUDE.md`, `docs/lab-settings.md`, `ds-interfaces-v1.md` and `reference-ds-stack.md` before you write code.

## Goal

A monitor watches the triage model in three separate ways: its inputs (data drift), its answers (prediction drift) and its labelled error rate (accuracy regression). Before any drift is injected, a false-alarm budget is fixed: each monitor may alarm on at most 10 of 1,000 control batches. Thresholds are calibrated on one set of control streams and the budget is checked on a second set. Then seeded drifts of six types are injected, and each monitor is scored per type: detected within a fixed horizon in k of 20 streams, the delay in batches, the channel it named. All of this runs offline from seeds. A small stack, `19-monitor`, runs the same detectors on a schedule, and a few live drills only confirm that the deployed monitor raises the same alarms.

## What it proves

Monitoring as a measured instrument: a false-alarm rate, a detection probability and a delay, each with an exact bound. Statistical process control, control of many channels at once, delayed labels, and the difference between data drift, model drift and accuracy regression. A replacement built from Lambda, EventBridge Scheduler, S3 and CloudWatch for a managed monitor that closed to new customers on 30 July 2026 (SageMaker Model Monitor). It answers draft EU GMP Annex 22, section 10 (performance and input-drift monitoring). No regulated use; synthetic data.

## Size

Two sessions of about five hours. Session A, offline: the `stream` generator, the detectors, calibration, the plan. Session B: the stack `19-monitor`, the workflow `drift-drills.yml`, full scoring, live drills. Live model calls: 0. Planned cost about 0.5 USD (an estimate), cap 2 USD.

## Day-one inputs

- From `ds-interfaces-v1.md`: the seed rule, `labsim-taskset/v1`, the task and label lines of `triage` (a stream uses the same fields), `inference-log-v1`, and the `stats-golden-v1` case with your own helper.
- Your own generator for the family `stream`, written from those lines. When Brief 16 hands over `labsim.core`, import it at a pinned commit and check that the bytes stay the same.
- A stand-in scorer: a multinomial logistic model trained on the `reference` rows, stored as JSON coefficients with its hash. No pickle.
- Later: `brief-17/handover/inference-log-sample-v1.ndjson` for a shape check. The live inference log is SHOULD.

## Session A: streams, detectors, budget, plan

0. **Probe and permissions.** `brief-19/probe.yaml`: create and delete one EventBridge Scheduler schedule, one metric in the namespace `RL/DS` and one alarm (they write); read the Lambda account settings; create one function from a zip with `numpy` and `scipy` and delete it. Hand in `brief-19/bootstrap/roles.yaml` and `brief-19/bootstrap/policies/`: the new roles `rl-ds-fn-monitor` and `rl-ds-ci-drill`, and the parts `rl-ds-ci-apply.brief-19.json.tftpl` and `rl-ds-ci-plan.brief-19.json.tftpl` with the exact names of this stack.
1. **Generator** `brief-19/b19_stream/` for `stream-v1`: `reference` with 20,000 rows; `control_a` and `control_b` with 30 streams of 60 batches each; `drift` with 20 streams per type; a batch is 200 tasks. The injection manifest is a label file: stream, type, onset batch (seeded, between 11 and 40), size. Six types, sizes fixed in `dgp.yaml`:
   - `covariate_shift`: one signal feature moves by 0.5 SD;
   - `gradual_ramp`: one feature moves by 0.05 SD more in every batch;
   - `broken_feature`: one feature is 0 in 30 of 100 rows;
   - `class_mix`: the share of the largest class goes from 0.30 to 0.50;
   - `concept_swap`: two classes exchange their meaning; the inputs keep their distribution;
   - `unseen_class`: 20 of 100 tasks come from a seventh prototype.
2. **Frozen set.** The rows, about 2.2 million, never enter Git. `brief-19/fixtures/labsim/v1/stream-v1/` holds `manifest.json` with every file hash, `dgp.yaml`, the injection manifest and `SHA256SUMS`. `brief-19/ci/offline.sh` rebuilds `reference` and one stream per split and type and compares hashes; a job outside the required check rebuilds all.
3. **Scorer.** Add `pred` and `p_max` to every row, as in `inference-log-v1`. Labels arrive 3 batches late.
4. **Budget first.** Each monitor may alarm on at most 10 of 1,000 control batches. With one batch a day that is one false alarm in 100 days. Calibration aims at 3 of 1,000. The check on the 1,800 batches of `control_b` passes with at most 10 alarms (exact one-sided 95% upper bound: 9.4 of 1,000). At a true rate of 3 of 1,000 the check passes in 0.98 of cases, at 5 of 1,000 in 0.71.
5. **Three monitors**, hand-written in `brief-19/b19_monitor/` with `numpy` and `scipy` distributions only:
   - data drift: per batch a two-sample KS test against `reference` for each of the 10 signal features, a chi-square test for the `service` mix and one for the share of zero or missing values. Twelve channels with Bonferroni: 0.003/12 = 0.00025 per test. Also a two-sided CUSUM on the standardised batch mean of each feature (reference value 0.5). The monitor names the channel with the strongest signal.
   - prediction drift: a chi-square test on the predicted class mix and a KS test on `p_max`.
   - accuracy regression: a Bernoulli CUSUM on the labelled errors of each batch, in control at the reference error rate, tuned to a rise of 0.10.
6. **What to expect** (one channel, independent batches; test these numbers):
   - KS at 0.00025 with 200 rows against 20,000: power 0.99 for 0.5 SD, 0.44 for 0.3 SD, 0.10 for 0.2 SD.
   - CUSUM with limit 4: a false alarm every 335 batches one-sided, 168 two-sided; a shift of one standard error is seen in 8.4 batches. Limit 5: 931, 465 and 10.4.
   - A lasting shift of 0.25 SD is 3.5 standard errors of a batch mean: a CUSUM with limit 5.5 sees it in about 2.4 batches.
   - Accuracy chart with limit 6: a false alarm in 0.02 of control streams; a rise from 0.20 to 0.30 is seen within 3 labelled batches in 0.98 of streams, a rise to 0.25 within 5 batches in only 0.46.
7. **Baselines** on the same streams: a static limit on every batch mean (the lowest and highest of 100 reference batch means) and the rule "PSI above 0.2".
8. **Calibrate on `control_a` only.** Set every limit so that the monitor alarms on about 3 of 1,000 batches. Write `brief-19/plan/thresholds-v1.json`.
9. **Plan** `brief-19/plan/analysis-plan-v1.yaml`: budget, thresholds hash, horizon H (5 batches; 15 for `gradual_ramp`), the unit (stream), the number of configurations tried, and the matrix below. Hash it; the owner tags it. Only then are `control_b` and `drift` scored.

   |Type|Data drift|Prediction drift|Accuracy|
   |---|---|---|---|
   |`covariate_shift`|expected|measured|measured|
   |`gradual_ramp`|expected|measured|measured|
   |`broken_feature`|expected|measured|measured|
   |`class_mix`|measured|expected|measured|
   |`concept_swap`|not expected|not expected|expected|
   |`unseen_class`|expected|measured|expected|

10. **Skeleton demo.** `python -m b19_monitor.demo` replays one `covariate_shift` stream of the stub and prints the alarm batch and the named channel beside the manifest row.

## Session B: stack, scoring, live drills

11. **Stack** `brief-19/infra/19-monitor/`: the function `rl-ds-monitor` (role `rl-ds-fn-monitor`), the schedule `rl-ds-monitor` every 15 minutes with the prefix as a parameter (`drill/` now, `inference-log/` later), the parameter `/rl/ds/monitor/enabled`, and at most 4 alarms: `rl-ds-monitor-data-drift`, `rl-ds-monitor-prediction-drift`, `rl-ds-monitor-accuracy`, `rl-ds-monitor-heartbeat`. State and alarm log go to `monitor/` in the runs bucket. A zip above 50 MB is uploaded through `packages/19-monitor/`. No S3 event trigger.
12. **Workflow** `drift-drills.yml`: started by hand, role `rl-ds-ci-drill`. It writes the batches of the chosen streams to `drill/<drill_run_id>/`, waits for the result object in `monitor/`, compares it with the offline alarm log and keeps the result lines as a job artifact.
13. **Scoring** in `brief-19/b19_score/`, offline, on `control_b` and `drift`. The unit is the stream. For every type and monitor: detected within H in k of 20 with the exact one-sided lower bound (20 of 20 gives 0.86, 19 gives 0.78, 18 gives 0.72); the delay in batches as median and range, with misses censored at H and never dropped; the channel named, k of n, beside the chance level of 1 in 12. An alarm before the onset is a false alarm and stays in the table. Write `brief-19/results/*.ndjson`.
14. **Two method tables**, built in CI:
    - a CUSUM with limit 5 on noise with a lag-1 correlation of 0.5 alarms falsely every 110 batches, not every 931;
    - a baseline estimated from 2,000 rows (10 batches' worth) gives a false alarm in 0.23 of control runs of 30 batches, against 0.06 with a known baseline; with 20,000 rows it is 0.06.
15. **Live drills**: 8 runs, one stream per type and two control streams. They only confirm the wiring: the alarm batch and channel must equal the offline result. One more run with `/rl/ds/monitor/enabled` not `true`: no drift alarm, and the heartbeat alarm fires.
16. **README table**: drift type, monitor, expected or measured, detected within H as k of 20 with lower bound, delay in batches (median, range, misses censored), channel named k of n, false alarms on `control_b` as x of 1,800 with upper bound. A second table: live equals offline, k of 8. The baselines are rows of the same table.

    Footer: "Rates come from simulated streams with independent batches and the injected sizes. The live drills are too few for rates: they show only that the deployed monitor raises the same alarms. Shifts smaller than the injected ones are not claimed."
17. **Closing files.** `brief-19/DECISIONS.md`, `brief-19/TALK.md`, `brief-19/validation/claims.yaml`, and `brief-19/docs/adr/0001-budget-first-and-hand-written-detectors.md`.

## Hand-ins

- To Brief 16: `brief-19/ci/offline.sh`, the roles and policy parts in `brief-19/bootstrap/`, `brief-19/probe.yaml`, `brief-19/infra/19-monitor/`, `brief-19/results/*.ndjson`, `brief-19/validation/claims.yaml`. Tell the Brief 16 session about `drift-drills.yml`: it is the only file that may assume `rl-ds-ci-drill`.
- To all: the frozen set `brief-19/fixtures/labsim/v1/stream-v1/` under `labsim-taskset/v1`.

## SHOULD

- A CloudWatch anomaly detection band on one metric as the managed baseline, scored on the same live drills. It counts as 3 alarm metrics and trains for days, so it needs the owner's decision on the alarm limit.
- The same function on the live inference log of Brief 17 (`inference-log/dt=<day>/`).
- Naming the channel as a ranking: top 1 and top 3 beside their chance levels.
- Stream detectors of `river` (ADWIN, Page-Hinkley) as offline baselines.

## OPTIONAL

- RCAEval RE1-OB (CC BY 4.0, 31 MB), fetched by checksum outside the required check: delay against its `inject_time`. Record it in `DATA-LICENCES.md`.
- A forecast of daily cost: seasonal naive against AutoETS, rolling origin, error scaled by the seasonal naive error, interval coverage as k of n. With 21 to 42 daily points say that no monthly pattern can be seen.

## Known pitfalls

- SageMaker Model Monitor is closed to new customers, and data capture never covered serverless endpoints. Do not plan with either.
- PSI with the usual limits is noise on small windows: without drift it exceeds 0.1 in 0.42 of batches of 100 rows and in 0.04 at 200.
- Many channels: 20 tests at 0.05 alarm in 0.64 of batches. Split the level.
- Every batch is a new test: a level of 0.05 per batch alarms in 0.79 of control runs of 30 batches.
- An estimated baseline drifts by itself. The reference needs about 100 batches' worth of rows, and limits come from control streams.
- Run lengths assume independent points. Chart batch statistics or residuals, never raw correlated series.
- Input monitors cannot see a concept swap. Only labelled accuracy can, and labels are late.
- The CUSUM table of the NIST handbook (336 and 930) is one-sided. A two-sided chart alarms twice as often.
- Do not report a 95th percentile of delays from 20 runs: the largest of 10 delays exceeds the true 90th percentile with probability 0.65.
- Limits tuned on the streams they are scored on look better than they are. Keep `control_a` and `control_b` apart.
- `GetMetricData` is always charged. Read objects in `monitor/`; never poll metrics.
- The manifest is a label file. The monitor role cannot read it, and no key under `drill/` names a drift type.

## Steps for the owner

- Merge the permissions; apply the bootstrap and `19-monitor`; run the probe.
- Tag the plan before `control_b` and `drift` are scored.
- Set `/rl/ds/monitor/enabled`, start `drift-drills.yml`, save the alarm history of one drill, masked.
- Decide on the anomaly band. Destroy the stack after the drills.

## Acceptance checks

- CI is green without AWS: detectors against the golden cases and `scipy`, the rebuilt subset equal to its hashes, a leak test, the replay of the committed alarm log.
- The plan tag is older than the first scoring of `control_b` and `drift`.
- Every monitor is shown as x of 1,800 control batches with the exact upper bound. A broken budget stays in the table.
- Every type and monitor is shown as k of 20 with its bound, the delay as median and range, misses censored. Every "expected" cell below 18 of 20 is listed as a failure.
- The `concept_swap` row shows the measured count of the input monitors beside the accuracy monitor.
- The two method tables are built by CI.
- Live: 8 of 8 runs give the offline alarm batch and channel; with the switch off no drift alarm is raised and the heartbeat alarm fires.
- The stack has at most 4 alarms and nothing billed by the hour; `rl-ds-budget` shows 0 model calls.

## Out of scope

Retraining. Root-cause analysis beyond naming the channel. Drift of text or embeddings. Managed monitors in the MUST part. Any rate from live data.

## Understanding check

1. What is the difference between data drift, prediction drift and accuracy regression, and which monitor can see a concept swap?
2. Why is the budget fixed before the drills, and why are limits set and checked on different control streams?
3. A monitor tests 12 channels on every batch. What happens over 30 batches without a correction?
4. Why does a baseline from 2,000 rows cause false alarms on batches of 200 rows?
5. What do 20 of 20 detected streams allow you to say, and what do 8 live drills allow?
