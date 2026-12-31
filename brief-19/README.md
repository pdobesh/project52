# Brief 19: Drift drills with a false-alarm budget

<!-- b19:status:begin -->
Status: the frozen set is committed; the two method tables are simulated (source `sim`); the limits are calibrated on `control_a`; `control_b` and the drift streams are scored; the live drills are compared.
A plan tag is recorded.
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

Proposed from the counts of table 1 (the owner has not decided):

- rely on data drift for the injected input changes (`covariate_shift`, `gradual_ramp`,
  `broken_feature`), on prediction drift for `class_mix`, and on accuracy for `concept_swap`, which the
  two label-free monitors did not show (data drift 1 of 20 streams, prediction drift 0 of 20; accuracy
  20 of 20);
- `unseen_class` was detected in 20 of 20 streams by all three;
- do not use the data-drift channel name alone as the root cause of a broken feature: it named the
  zero-share channel, and the broken feature itself in 0 of 20 streams (table 1, "strict").

The claim is limited to the injected sizes on simulated streams. The design choices are in
[ADR 0001](docs/adr/0001-budget-first-and-hand-written-detectors.md) and
[ADR 0002](docs/adr/0002-eventbridge-rule-and-drill-job.md), ADR 0001 Proposed and ADR 0002 Accepted (2026-12-26).

## 3. Metric and plan, before the score

Three monitors watch the triage model: data drift (its inputs), prediction drift (its answers) and
accuracy regression (its labelled error rate, with labels 3 batches late).

- **Budget, fixed first:** each monitor may alarm on at most 10 of 1,000 control batches. Limits are
  set on `control_a` only and checked on `control_b`: at most 10 alarm batches of 1,800 and at most
  8 of 30 streams with an alarm.
- **Data:** simulated streams from a committed seed (below).
- **Unit:** the stream. **Bounds:** exact, one-sided 95%.
- **Detection:** within H batches of the onset, H = 5, and 15 for `gradual_ramp`. A miss is censored
  at H and stays in the table. An alarm before the onset is a false alarm.
- **Drift types:** `covariate_shift`, `gradual_ramp`, `broken_feature`, `class_mix`, `concept_swap`,
  `unseen_class`, with sizes fixed before scoring.
- **Order:** the plan is hashed and tagged before `control_b` and `drift` are scored and before the
  first live drill.

### Frozen set

The two tables below describe simulated data (source `sim`); they hold no measurement.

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
Tag `plan-b19-v1`: recorded.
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

In table 1 (source `measured`, simulated streams) `psi` alarmed on 1 of 1,800 `control_b` batches
(upper 0.0026) and detected 20 of 20 streams (lower 0.861) on each of `covariate_shift`,
`gradual_ramp`, `broken_feature` and `unseen_class`, 17 of 20 on `class_mix` and 0 of 20 on
`concept_swap`. `static-limit` alarmed on 338 of 1,800 batches (upper 0.2036).

Two further controls are cells of the same table. A method that must fail: data drift and prediction
drift on `concept_swap`, where the inputs keep their distribution (`not expected`). A positive control
for their silence: the accuracy monitor on the same streams (`expected`).

## 5. Counts with intervals

### Table 1: detection and false alarms

Planned source: measured; detectors run on simulated streams.

<!-- b19:table1:begin -->
Source `measured`: the detectors ran on simulated streams; the counts estimate detection and false alarms for these streams. Unit: the stream. Run `b19-20261226T114601Z-f29147a9`, plan `ec116587a96f3cf3e26c6138551e6b053d3d26b5b9c6eb517365de4f8a3c7de0`. Bounds are exact, one-sided 95%. The plan sets bounds on detection and on false alarms on `control_b`. The other bounds here are descriptive; the one beside a named channel is conditional on detection. For `accuracy`, whose labels arrive 3 batches late, "before onset" means that the alarm saw only batches before the onset.

| Type | Monitor | Expectation | Detected within H | Delay, batches | Channel named | Alarm before onset | False alarms, `control_b` |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `covariate_shift` | `data-drift` | expected | 20 of 20 (lower 0.861), H = 5 | median 1; range 1 to 1; missed 0 of 20 | 20 of 20 (lower 0.861); chance 1 of 12 | 0 of 20 (upper 0.139) | 4 of 1,800 (upper 0.0051) batches; 4 of 30 (upper 0.280) streams |
| `covariate_shift` | `prediction-drift` | measured | 1 of 20 (lower 0.003), H = 5 | median ≥ 5; range 1 to ≥ 5; missed 19 of 20 | — (named: `pred_mix` 1) | 0 of 20 (upper 0.139) | 7 of 1,800 (upper 0.0073) batches; 7 of 30 (upper 0.394) streams |
| `covariate_shift` | `accuracy` | measured | 0 of 20 (lower 0.000), H = 5 | ≥ 5; missed 20 of 20 | — | 2 of 20 (upper 0.283) | 5 of 1,800 (upper 0.0058) batches; 4 of 30 (upper 0.280) streams |
| `covariate_shift` | `static-limit` | baseline | 20 of 20 (lower 0.861), H = 5 | median 1; range 1 to 1; missed 0 of 20 | 20 of 20 (lower 0.861); chance 1 of 11 | 18 of 20 (upper 0.982) | 338 of 1,800 (upper 0.2036) batches; 30 of 30 (upper 1.000) streams |
| `covariate_shift` | `psi` | baseline | 20 of 20 (lower 0.861), H = 5 | median 1; range 1 to 2; missed 0 of 20 | 20 of 20 (lower 0.861); chance 1 of 13 | 0 of 20 (upper 0.139) | 1 of 1,800 (upper 0.0026) batches; 1 of 30 (upper 0.149) streams |
| `gradual_ramp` | `data-drift` | expected | 20 of 20 (lower 0.861), H = 15 | median 5; range 4 to 7; missed 0 of 20 | 20 of 20 (lower 0.861); chance 1 of 12 | 0 of 20 (upper 0.139) | 4 of 1,800 (upper 0.0051) batches; 4 of 30 (upper 0.280) streams |
| `gradual_ramp` | `prediction-drift` | measured | 5 of 20 (lower 0.104), H = 15 | median ≥ 15; range 9 to ≥ 15; missed 15 of 20 | — (named: `pred_mix` 5) | 1 of 20 (upper 0.216) | 7 of 1,800 (upper 0.0073) batches; 7 of 30 (upper 0.394) streams |
| `gradual_ramp` | `accuracy` | measured | 0 of 20 (lower 0.000), H = 15 | ≥ 15; missed 20 of 20 | — | 0 of 20 (upper 0.139) | 5 of 1,800 (upper 0.0058) batches; 4 of 30 (upper 0.280) streams |
| `gradual_ramp` | `static-limit` | baseline | 20 of 20 (lower 0.861), H = 15 | median 3; range 1 to 6; missed 0 of 20 | 10 of 20 (lower 0.302); chance 1 of 11 | 16 of 20 (upper 0.929) | 338 of 1,800 (upper 0.2036) batches; 30 of 30 (upper 1.000) streams |
| `gradual_ramp` | `psi` | baseline | 20 of 20 (lower 0.861), H = 15 | median 8; range 6 to 10; missed 0 of 20 | 20 of 20 (lower 0.861); chance 1 of 13 | 1 of 20 (upper 0.216) | 1 of 1,800 (upper 0.0026) batches; 1 of 30 (upper 0.149) streams |
| `broken_feature` | `data-drift` | expected | 20 of 20 (lower 0.861), H = 5 | median 1; range 1 to 1; missed 0 of 20 | 20 of 20 (lower 0.861); strict 0 of 20; chance 2 of 12 | 2 of 20 (upper 0.283) | 4 of 1,800 (upper 0.0051) batches; 4 of 30 (upper 0.280) streams |
| `broken_feature` | `prediction-drift` | measured | 1 of 20 (lower 0.003), H = 5 | median ≥ 5; range 2 to ≥ 5; missed 19 of 20 | — (named: `pred_mix` 1) | 0 of 20 (upper 0.139) | 7 of 1,800 (upper 0.0073) batches; 7 of 30 (upper 0.394) streams |
| `broken_feature` | `accuracy` | measured | 0 of 20 (lower 0.000), H = 5 | ≥ 5; missed 20 of 20 | — | 0 of 20 (upper 0.139) | 5 of 1,800 (upper 0.0058) batches; 4 of 30 (upper 0.280) streams |
| `broken_feature` | `static-limit` | baseline | 19 of 20 (lower 0.784), H = 5 | median 1; range 1 to ≥ 5; missed 1 of 20 | 15 of 19 (lower 0.581); strict 15 of 19; chance 1 of 11 | 20 of 20 (upper 1.000) | 338 of 1,800 (upper 0.2036) batches; 30 of 30 (upper 1.000) streams |
| `broken_feature` | `psi` | baseline | 20 of 20 (lower 0.861), H = 5 | median 1; range 1 to 1; missed 0 of 20 | 20 of 20 (lower 0.861); strict 20 of 20; chance 1 of 13 | 0 of 20 (upper 0.139) | 1 of 1,800 (upper 0.0026) batches; 1 of 30 (upper 0.149) streams |
| `class_mix` | `data-drift` | measured | 20 of 20 (lower 0.861), H = 5 | median 1; range 1 to 2; missed 0 of 20 | — (named: `x_01` 14, `x_04` 1, `x_08` 5) | 2 of 20 (upper 0.283) | 4 of 1,800 (upper 0.0051) batches; 4 of 30 (upper 0.280) streams |
| `class_mix` | `prediction-drift` | expected | 20 of 20 (lower 0.861), H = 5 | median 1; range 1 to 2; missed 0 of 20 | — (named: `pred_mix` 20) | 1 of 20 (upper 0.216) | 7 of 1,800 (upper 0.0073) batches; 7 of 30 (upper 0.394) streams |
| `class_mix` | `accuracy` | measured | 0 of 20 (lower 0.000), H = 5 | ≥ 5; missed 20 of 20 | — | 0 of 20 (upper 0.139) | 5 of 1,800 (upper 0.0058) batches; 4 of 30 (upper 0.280) streams |
| `class_mix` | `static-limit` | baseline | 20 of 20 (lower 0.861), H = 5 | median 1; range 1 to 2; missed 0 of 20 | — (named: `p_max` 1, `x_01` 10, `x_03` 2, `x_04` 3, `x_08` 4) | 20 of 20 (upper 1.000) | 338 of 1,800 (upper 0.2036) batches; 30 of 30 (upper 1.000) streams |
| `class_mix` | `psi` | baseline | 17 of 20 (lower 0.656), H = 5 | median 2; range 1 to ≥ 5; missed 3 of 20 | — (named: `pred_mix` 8, `x_01` 6, `x_08` 3) | 0 of 20 (upper 0.139) | 1 of 1,800 (upper 0.0026) batches; 1 of 30 (upper 0.149) streams |
| `concept_swap` | `data-drift` | not expected | 1 of 20 (lower 0.003), H = 5 | median ≥ 5; range 4 to ≥ 5; missed 19 of 20 | — (named: `x_04` 1) | 0 of 20 (upper 0.139) | 4 of 1,800 (upper 0.0051) batches; 4 of 30 (upper 0.280) streams |
| `concept_swap` | `prediction-drift` | not expected | 0 of 20 (lower 0.000), H = 5 | ≥ 5; missed 20 of 20 | — | 1 of 20 (upper 0.216) | 7 of 1,800 (upper 0.0073) batches; 7 of 30 (upper 0.394) streams |
| `concept_swap` | `accuracy` | expected | 20 of 20 (lower 0.861), H = 5 | median 4; range 4 to 4; missed 0 of 20 | — (named: `error_rate` 20) | 0 of 20 (upper 0.139) | 5 of 1,800 (upper 0.0058) batches; 4 of 30 (upper 0.280) streams |
| `concept_swap` | `static-limit` | baseline | 13 of 20 (lower 0.442), H = 5 | median 3.5; range 1 to ≥ 5; missed 7 of 20 | — (named: `p_max` 2, `x_02` 1, `x_03` 4, `x_06` 6) | 20 of 20 (upper 1.000) | 338 of 1,800 (upper 0.2036) batches; 30 of 30 (upper 1.000) streams |
| `concept_swap` | `psi` | baseline | 0 of 20 (lower 0.000), H = 5 | ≥ 5; missed 20 of 20 | — | 0 of 20 (upper 0.139) | 1 of 1,800 (upper 0.0026) batches; 1 of 30 (upper 0.149) streams |
| `unseen_class` | `data-drift` | expected | 20 of 20 (lower 0.861), H = 5 | median 1; range 1 to 2; missed 0 of 20 | — (named: `x_01` 3, `x_09` 3, `x_10` 14) | 0 of 20 (upper 0.139) | 4 of 1,800 (upper 0.0051) batches; 4 of 30 (upper 0.280) streams |
| `unseen_class` | `prediction-drift` | measured | 20 of 20 (lower 0.861), H = 5 | median 1; range 1 to 1; missed 0 of 20 | — (named: `pred_mix` 20) | 0 of 20 (upper 0.139) | 7 of 1,800 (upper 0.0073) batches; 7 of 30 (upper 0.394) streams |
| `unseen_class` | `accuracy` | expected | 20 of 20 (lower 0.861), H = 5 | median 4; range 4 to 4; missed 0 of 20 | — (named: `error_rate` 20) | 0 of 20 (upper 0.139) | 5 of 1,800 (upper 0.0058) batches; 4 of 30 (upper 0.280) streams |
| `unseen_class` | `static-limit` | baseline | 20 of 20 (lower 0.861), H = 5 | median 1; range 1 to 1; missed 0 of 20 | — (named: `x_10` 20) | 19 of 20 (upper 0.997) | 338 of 1,800 (upper 0.2036) batches; 30 of 30 (upper 1.000) streams |
| `unseen_class` | `psi` | baseline | 20 of 20 (lower 0.861), H = 5 | median 1; range 1 to 2; missed 0 of 20 | — (named: `x_01` 5, `x_09` 2, `x_10` 13) | 0 of 20 (upper 0.139) | 1 of 1,800 (upper 0.0026) batches; 1 of 30 (upper 0.149) streams |

Each bound holds for one cell; there is no correction for the number of cells. The bound on alarm batches assumes independent batches; batches of one stream share detector state. The bound on alarm streams has the stream as its unit.
<!-- b19:table1:end -->

<!-- b19:budget:begin -->
Source `measured`: simulated streams of `control_b`. Budget of each monitor: at most 10 alarm batches and at most 8 streams with an alarm. All three monitors: met.

| Arm | Role | Alarm batches (upper 95%) | Batches that can alarm (upper 95%) | Streams with an alarm (upper 95%) | Budget |
| --- | --- | --- | --- | --- | --- |
| `data-drift` | monitor | 4 of 1,800 (upper 0.0051) | — | 4 of 30 (upper 0.280) | met |
| `prediction-drift` | monitor | 7 of 1,800 (upper 0.0073) | — | 7 of 30 (upper 0.394) | met |
| `accuracy` | monitor | 5 of 1,800 (upper 0.0058) | 5 of 1,710 (upper 0.0061) | 4 of 30 (upper 0.280) | met |
| `static-limit` | baseline | 338 of 1,800 (upper 0.2036) | — | 30 of 30 (upper 1.000) | reported only |
| `psi` | baseline | 1 of 1,800 (upper 0.0026) | — | 1 of 30 (upper 0.149) | reported only |

Positive control of the counts above: drift streams detected by each arm, over the six types: `data-drift` 101 of 120, `prediction-drift` 47 of 120, `accuracy` 40 of 120, `static-limit` 112 of 120, `psi` 97 of 120. A zero of an arm that detected none shows nothing.

The bound on alarm batches assumes independent batches; batches of one stream share detector state. The bound on alarm streams has the stream as its unit.
<!-- b19:budget:end -->

The bound over control batches holds only for independent batches; the bound over control streams
decides as well. A broken budget stays in the table.

### Table 2: live equals offline

<!-- b19:table2:begin -->
| Live drill (source `measured`) | Result | Exact 95% interval |
| --- | --- | --- |
| Live equals offline | 8 of 8 (different 0, no answer 0, missing 0) | 0.631 to 1.000 |
| Switch off (1 run) | no result object, as required | not computed |

The live drills are too few for rates: they show only that the deployed monitor raises the same alarms. They are not pooled with the offline results.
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

The brief plans about USD 0.5 for the stack and the drills (an estimate, not a measurement), with a cap
of USD 2.

## 7. Failures

<!-- b19:failures:begin -->
No expected cell is below 18 of 20 detected streams, and every monitor is within its budget.

This block does not list failed rebuilds, deviations from the plan or acceptance checks.
<!-- b19:failures:end -->

Seen in the score: data drift named the broken feature itself in 0 of 20 `broken_feature` streams; it
named the zero-share channel (table 1, "strict").

Found before any scoring:

- The per-test level of the brief alone uses the whole calibration target, and the CUSUM adds more. The
  target is divided between the tests and the CUSUM.
- Deviation from the lab rules: when the model digest differs from the manifest, the scorer stops and
  writes nothing. It has no fallback rules.

<!-- b19:claims:begin -->
Acceptance checks of the brief and of the plan, 15 claims in [`claims.yaml`](validation/claims.yaml): 13 met, 2 not met, 0 not run. A check without its evidence is not met.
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
