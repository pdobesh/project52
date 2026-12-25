# Brief 19: Drift drills with a false-alarm budget

<!-- b19:status:begin -->
Status: skeleton. Nothing has been measured yet: no calibration check, no scoring, no live drill.
No plan is hashed or tagged yet. Every result below reads "not measured yet".
<!-- b19:status:end -->

Synthetic data, no regulated use.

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
- **Unit:** the stream. **Bounds:** exact, one-sided 95%.
- **Detection:** within H batches of the onset, H = 5, and 15 for `gradual_ramp`. A miss is censored
  at H and stays in the table. An alarm before the onset is a false alarm.
- **Drift types:** `covariate_shift`, `gradual_ramp`, `broken_feature`, `class_mix`, `concept_swap`,
  `unseen_class`, with sizes fixed before scoring.
- **Order:** the plan is hashed and tagged before `control_b` and `drift` are scored and before the
  first live drill.

<!-- b19:plan:begin -->
Plan hash: not measured yet. Thresholds hash: not measured yet. Tag `plan-b19-v1`: not created.
Number of configurations tried: not measured yet.
<!-- b19:plan:end -->

## 4. Baseline

Two rules without calibration run on the same streams and their false alarms are counted the same way:
`static-limit` (a batch mean below the lowest or above the highest reference batch mean) and `psi`
(population stability index above the usual limit of one fifth). They are rows of table 1.

## 5. Counts with intervals

### Table 1: detection and false alarms

Planned source: measured; detectors run on simulated streams.

<!-- b19:table1:begin -->
| Type | Monitor | Expectation | Detected within H | Delay, batches | Channel named | Alarm before onset | False alarms, `control_b` |
|---|---|---|---|---|---|---|---|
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

The bound over control batches holds only for independent batches; the bound over control streams
decides as well. A broken budget stays in the table.

### Table 2: live equals offline

<!-- b19:table2:begin -->
Live drills: not run. No claim about the deployed monitor.
<!-- b19:table2:end -->

### Method table 1: a CUSUM on correlated noise

<!-- b19:method1:begin -->
| Noise | Simulated runs | Mean batches between false alarms |
|---|---|---|
| independent | not measured yet | not measured yet |
| lag-1 correlation | not measured yet | not measured yet |
<!-- b19:method1:end -->

### Method table 2: an estimated baseline

<!-- b19:method2:begin -->
| Baseline | Control runs with a false alarm |
|---|---|
| known | not measured yet |
| estimated from 2,000 rows | not measured yet |
| estimated from 20,000 rows | not measured yet |
<!-- b19:method2:end -->

<!-- b19:footer:begin -->
Rates come from simulated streams with independent batches and the injected sizes. The live drills are too few for rates: they show only that the deployed monitor raises the same alarms. Shifts smaller than the injected ones are not claimed.
<!-- b19:footer:end -->

## 6. Cost

<!-- b19:cost:begin -->
AWS cost: not measured yet. Package size: not measured yet. Live model calls: not measured yet
(planned: none).
<!-- b19:cost:end -->

## 7. Failures

<!-- b19:failures:begin -->
Not measured yet. This section will list every "expected" cell below its pass mark, every monitor over
the budget, every live run that differs or gives no result, failed rebuilds, deviations from the plan
and acceptance checks that are not met.
<!-- b19:failures:end -->

## 8. What it does not show

- Shifts smaller than the injected sizes.
- Any rate from live drills.
- Behaviour with correlated batches, text or embedding drift, or real data.
- Root cause beyond naming a channel, or what retraining would change.
- Fitness for regulated use. The monitoring design is modelled on draft EU GMP Annex 22, section 10.

## 9. Run

From `brief-19/` in WSL, with Python 3.12 and the pinned requirements (not run yet as a whole):

```bash
bash ci/offline.sh
```

## 10. AI assistance

A coding agent wrote plans, code and text of this brief; [DECISIONS.md](DECISIONS.md) records what the
owner reviewed or changed.
