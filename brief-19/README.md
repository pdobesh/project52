# Brief 19: Drift drills with a false-alarm budget

<!-- b19:status:begin -->
Status: the frozen set is committed; the two method tables are simulated (source `sim`); the limits are calibrated on `control_a`.
Not measured yet: budget check on `control_b`, drift scoring, live drills. No record of a plan tag is committed.
<!-- b19:status:end -->

Synthetic data, no regulated use.

The tables and the status, plan, cost and failure texts between `b19:` markers, except the footer, are
generated from committed files by `b19_score/readme_blocks.py`; `ci/offline.sh` fails when one differs
from a rebuild.

## 1. Problem

A monitor that runs is often trusted although nobody has measured what it sees, how often it alarms
without cause, or how late it is. A concept swap (two classes exchange their meaning) leaves the
inputs unchanged, so a monitor of inputs cannot see it.

## 2. Decision

To be decided from the measurements: which monitor is relied on for which drift type, and what is not
claimed for it. No decision is taken before the scores exist. The design choices are in
[ADR 0001](docs/adr/0001-budget-first-and-hand-written-detectors.md) and
[ADR 0002](docs/adr/0002-eventbridge-rule-and-drill-job.md), both Proposed.

## 3. Metric and plan, before the score

Three monitors watch the triage model: data drift (its inputs), prediction drift (its answers) and
accuracy regression (its labelled error rate, with labels 3 batches late).

- **Budget, fixed first:** each monitor may alarm on at most 10 of 1,000 control batches. Limits are
  set on `control_a` only and checked on `control_b`, by batches and by streams.
- **Data:** simulated streams from a committed seed (below).
- **Unit:** the stream. **Bounds:** exact, one-sided 95%.
- **Detection:** within H batches of the onset, H = 5, and 15 for `gradual_ramp`. A miss is censored
  at H and stays in the table. An alarm before the onset is a false alarm.
- **Drift types:** `covariate_shift`, `gradual_ramp`, `broken_feature`, `class_mix`, `concept_swap`,
  `unseen_class`, with sizes fixed before scoring.
- **Order:** the plan is hashed and tagged before `control_b` and `drift` are scored and before the
  first live drill.

### Frozen set

<!-- b19:set:begin -->
Frozen set `stream-v1`: 2,180,000 synthetic rows, seed 20270101, batches of 200 rows, 60 batches in a stream. The rows are not in Git; their hashes are in [`SHA256SUMS`](fixtures/labsim/v1/stream-v1/SHA256SUMS).
Task set hash `a3f47690f1980b6170a9bc654a9738de2e5cd7316a55713211311534e1f4b316`.

| Split | Streams | Rows |
| --- | --- | --- |
| `control_a` | 30 | 360,000 |
| `control_b` | 30 | 360,000 |
| `drift` | 120 | 1,440,000 |
| `reference` | - | 20,000 |

| Drift type | Size | Unit of the size |
| --- | --- | --- |
| `covariate_shift` | 0.5 | `sd` |
| `gradual_ramp` | 0.05 | `sd_per_batch` |
| `broken_feature` | 0.3 | `share_zero` |
| `class_mix` | 0.5 | `share_largest_class` |
| `concept_swap` | 0.24 | `share_swapped` |
| `unseen_class` | 0.2 | `share_unseen` |
<!-- b19:set:end -->

### Plan and calibration

<!-- b19:plan:begin -->
Plan hash: `ec116587a96f3cf3e26c6138551e6b053d3d26b5b9c6eb517365de4f8a3c7de0`.
Thresholds hash: `a41900483e15cbd5db4ff565c9e69ef4b4e4e9d3eacc7c6fa8766221ab5d8dc7`.
Tag `plan-b19-v1`: no record committed.
Number of configurations tried: 3.

- Stopping rule: Fixed extent. control_b and drift are scored once, in one run, with no interim look.
- Live model calls: call cap 0.
- A cell marked expected fails below 18 of 20 detected streams. 18 of 20 excludes a detection probability below 0.717 (exact, one-sided 95%).
- Budget of one monitor, both limits: at most 10 of 1,800 alarm batches and at most 8 of 30 streams with an alarm.
- The plan estimates the probability that all three monitors meet the budget at 0.69. This is a planning calculation from the calibration target, not a measurement.
<!-- b19:plan:end -->

The limits are set on `control_a` only:

<!-- b19:calibration:begin -->
Source `measured`: the detectors ran on the simulated streams of `control_a`. The target was 5 alarm batches per monitor. These counts were used to set the limits, so they are not the budget check.

| Monitor | Limits | Alarm batches on `control_a` (exact 95%) | Streams with an alarm (exact 95%) | Choice of the point |
| --- | --- | --- | --- | --- |
| `data-drift` | test 9.07384 (minus log p), CUSUM 7.537 (k = 0.5) | 5 of 1,800 (0.0009 to 0.0065) | 5 of 30 (0.056 to 0.347) | plateau |
| `prediction-drift` | test 6.935507 (minus log p) | 4 of 1,800 (0.0006 to 0.0057) | 4 of 30 (0.038 to 0.307) | jump |
| `accuracy` | CUSUM 3.75 (p0 = 0.202364, p1 = 0.302364) | 2 of 1,800 (0.0001 to 0.0040) | 2 of 30 (0.008 to 0.221) | jump |
<!-- b19:calibration:end -->

## 4. Baseline

Two rules without calibration run on the same streams and their false alarms are counted the same way:
`static-limit` (a batch mean below the lowest or above the highest reference batch mean) and `psi`
(population stability index above the usual limit of one fifth). They are rows of table 1.

Two further controls are cells of the same table. A method that must fail: data drift and prediction
drift on `concept_swap`, where the inputs keep their distribution (`not expected`). A positive control
for their silence: the accuracy monitor on the same streams (`expected`).

## 5. Counts with intervals

### Table 1: detection and false alarms

Planned source: measured; detectors run on simulated streams.

<!-- b19:table1:begin -->
| Type | Monitor | Expectation | Detected within H | Delay, batches | Channel named | Alarm before onset | False alarms, `control_b` |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `covariate_shift` | `data-drift` | expected | not measured yet | not measured yet | not measured yet | not measured yet | not measured yet |
| `covariate_shift` | `prediction-drift` | measured | not measured yet | not measured yet | not measured yet | not measured yet | not measured yet |
| `covariate_shift` | `accuracy` | measured | not measured yet | not measured yet | not measured yet | not measured yet | not measured yet |
| `covariate_shift` | `static-limit` | baseline | not measured yet | not measured yet | not measured yet | not measured yet | not measured yet |
| `covariate_shift` | `psi` | baseline | not measured yet | not measured yet | not measured yet | not measured yet | not measured yet |
| `gradual_ramp` | `data-drift` | expected | not measured yet | not measured yet | not measured yet | not measured yet | not measured yet |
| `gradual_ramp` | `prediction-drift` | measured | not measured yet | not measured yet | not measured yet | not measured yet | not measured yet |
| `gradual_ramp` | `accuracy` | measured | not measured yet | not measured yet | not measured yet | not measured yet | not measured yet |
| `gradual_ramp` | `static-limit` | baseline | not measured yet | not measured yet | not measured yet | not measured yet | not measured yet |
| `gradual_ramp` | `psi` | baseline | not measured yet | not measured yet | not measured yet | not measured yet | not measured yet |
| `broken_feature` | `data-drift` | expected | not measured yet | not measured yet | not measured yet | not measured yet | not measured yet |
| `broken_feature` | `prediction-drift` | measured | not measured yet | not measured yet | not measured yet | not measured yet | not measured yet |
| `broken_feature` | `accuracy` | measured | not measured yet | not measured yet | not measured yet | not measured yet | not measured yet |
| `broken_feature` | `static-limit` | baseline | not measured yet | not measured yet | not measured yet | not measured yet | not measured yet |
| `broken_feature` | `psi` | baseline | not measured yet | not measured yet | not measured yet | not measured yet | not measured yet |
| `class_mix` | `data-drift` | measured | not measured yet | not measured yet | not measured yet | not measured yet | not measured yet |
| `class_mix` | `prediction-drift` | expected | not measured yet | not measured yet | not measured yet | not measured yet | not measured yet |
| `class_mix` | `accuracy` | measured | not measured yet | not measured yet | not measured yet | not measured yet | not measured yet |
| `class_mix` | `static-limit` | baseline | not measured yet | not measured yet | not measured yet | not measured yet | not measured yet |
| `class_mix` | `psi` | baseline | not measured yet | not measured yet | not measured yet | not measured yet | not measured yet |
| `concept_swap` | `data-drift` | not expected | not measured yet | not measured yet | not measured yet | not measured yet | not measured yet |
| `concept_swap` | `prediction-drift` | not expected | not measured yet | not measured yet | not measured yet | not measured yet | not measured yet |
| `concept_swap` | `accuracy` | expected | not measured yet | not measured yet | not measured yet | not measured yet | not measured yet |
| `concept_swap` | `static-limit` | baseline | not measured yet | not measured yet | not measured yet | not measured yet | not measured yet |
| `concept_swap` | `psi` | baseline | not measured yet | not measured yet | not measured yet | not measured yet | not measured yet |
| `unseen_class` | `data-drift` | expected | not measured yet | not measured yet | not measured yet | not measured yet | not measured yet |
| `unseen_class` | `prediction-drift` | measured | not measured yet | not measured yet | not measured yet | not measured yet | not measured yet |
| `unseen_class` | `accuracy` | expected | not measured yet | not measured yet | not measured yet | not measured yet | not measured yet |
| `unseen_class` | `static-limit` | baseline | not measured yet | not measured yet | not measured yet | not measured yet | not measured yet |
| `unseen_class` | `psi` | baseline | not measured yet | not measured yet | not measured yet | not measured yet | not measured yet |
<!-- b19:table1:end -->

<!-- b19:budget:begin -->
| Arm | Role | Alarm batches (upper 95%) | Batches that can alarm (upper 95%) | Streams with an alarm (upper 95%) | Budget |
| --- | --- | --- | --- | --- | --- |
| `data-drift` | monitor | not measured yet | not measured yet | not measured yet | not measured yet |
| `prediction-drift` | monitor | not measured yet | not measured yet | not measured yet | not measured yet |
| `accuracy` | monitor | not measured yet | not measured yet | not measured yet | not measured yet |
| `static-limit` | baseline | not measured yet | not measured yet | not measured yet | not measured yet |
| `psi` | baseline | not measured yet | not measured yet | not measured yet | not measured yet |
<!-- b19:budget:end -->

The bound over control batches holds only for independent batches; the bound over control streams
decides as well. A broken budget stays in the table.

### Table 2: live equals offline

<!-- b19:table2:begin -->
Live drills: not run. No claim about the deployed monitor.
<!-- b19:table2:end -->

The two method tables are simulations (source `sim`). They estimate properties of the chart, not of the
three monitors, and are not pooled with any measured count.

### Method table 1: a CUSUM on correlated noise

<!-- b19:method1:begin -->
The simulation estimates a one-sided CUSUM (reference value 0.5, limit 5).

| Noise (source `sim`) | Simulated runs | Mean batches between false alarms (95%) | Alarm within 60 batches (exact 95%) | Value in the brief |
| --- | --- | --- | --- | --- |
| independent | 20,000 | 927.5 (914.7 to 940.2) | 1,159 of 20,000 (0.055 to 0.061) | 931 |
| lag-1 correlation 0.5 | 20,000 | 104.9 (103.6 to 106.3) | 8,451 of 20,000 (0.416 to 0.429) | 110 |
<!-- b19:method1:end -->

### Method table 2: an estimated baseline

<!-- b19:method2:begin -->
The simulation estimates a two-sided CUSUM (reference value 0.5, limit 5) over runs of 30 batches.

| Baseline (source `sim`) | Control runs with a false alarm (exact 95%) | Share in the brief |
| --- | --- | --- |
| known | 996 of 20,000 (0.047 to 0.053) | 0.06 |
| estimated from 2,000 rows | 4,497 of 20,000 (0.219 to 0.231) | 0.23 |
| estimated from 20,000 rows | 1,327 of 20,000 (0.063 to 0.070) | 0.06 |
<!-- b19:method2:end -->

<!-- b19:footer:begin -->
Rates come from simulated streams with independent batches and the injected sizes. The live drills are too few for rates: they show only that the deployed monitor raises the same alarms. Shifts smaller than the injected ones are not claimed.
<!-- b19:footer:end -->

## 6. Cost

<!-- b19:cost:begin -->
AWS cost: offline work USD 0 (no AWS); live drills not measured yet. Package size: not measured yet.
Live model calls: not measured yet (planned: none).
<!-- b19:cost:end -->

## 7. Failures

<!-- b19:failures:begin -->
Not measured yet. This section will list every "expected" cell below its pass mark, every monitor over
the budget, every live run that differs or gives no result, failed rebuilds, deviations from the plan
and acceptance checks that are not met.
<!-- b19:failures:end -->

Found before any scoring:

- The per-test level of the brief alone uses the whole calibration target, and the CUSUM adds more. The
  target is divided between the tests and the CUSUM.
- Deviation from the lab rules: when the model digest differs from the manifest, the scorer stops and
  writes nothing. It has no fallback rules.

<!-- b19:claims:begin -->
Acceptance checks of the brief and of the plan, 15 claims in [`claims.yaml`](validation/claims.yaml): 0 met, 15 not met, 0 not run. A check without its evidence is not met.
<!-- b19:claims:end -->

## 8. What it does not show

- Shifts smaller than the injected sizes.
- Any rate from live drills.
- Behaviour with correlated batches, text or embedding drift, or real data.
- Root cause beyond naming a channel, or what retraining would change.
- Fitness for regulated use. The monitoring design is modelled on draft EU GMP Annex 22, section 10.

## 9. Run

From `brief-19/` in WSL, with Python 3.12 and the pinned requirements installed and no `AWS_*` variable
set. No CI run is on record.

```bash
bash ci/offline.sh
```

After a committed input changes, `python -m b19_score.readme_blocks write` rebuilds the blocks.

## 10. AI assistance

A coding agent wrote plans, code and text of this brief; [DECISIONS.md](DECISIONS.md) records what the
owner reviewed or changed. What that file does not list as reviewed is not reviewed.
