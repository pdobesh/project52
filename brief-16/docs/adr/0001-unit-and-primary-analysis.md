# ADR 0001: the task is the unit, one comparison is primary

Status: accepted by the owner on 2026-12-28, before the plan was tagged.

## Context

A live comparison asks the same model the same tasks under two prompts. A task may be tried more than once.
The tasks are few (at most 200) and every call counts against a shared quota.

## Decision

1. The unit is the task. Trials of one task are reduced to one value before any interval or test.
2. Primary tests are exact tests on per-task values: exact McNemar for one trial per task, a sign-flip test on
   per-task mean differences for several. Intervals on a rate are Clopper-Pearson on one value per task, the t
   interval on per-task means below a rate of 0.85 (at 0.85 from 60 tasks) and the beta-binomial posterior above it.
3. One comparison is primary: prompt B against prompt A, with the sequential rule of the plan. Everything else
   (the rule baseline, guard metrics, the A/A run, the descriptive interval) is reported beside it and does not
   change the decision.

## Why

- Trials of one task are correlated. Counting them as independent observations gives intervals that are too
  narrow. The simulation study runs that mistake as a negative control (`wilson_pooled`), and `evalstats`
  refuses an interval over pooled trials at its row-level entry points.
- An exact test needs no assumption about the distribution of a difference at 30 to 200 tasks.
- A ranking of several configurations needs a correction for multiple comparisons and many more tasks. With
  200 tasks and a disagreement of 0.3 to 0.4 the smallest detectable difference for one comparison is already
  11.5 to 13 points. A ranking would report differences that the lab cannot tell apart.
- Looking after every task and stopping at p below 0.05 raises the false-positive rate (the negative control
  `mcnemar_every_task`). The e-value rule of the plan allows repeated looks.

## Evidence on 2026-12-27

Source: `sim`. No live call was made.

- The small grid passed on the CI runner (run 52139832899): both negative controls failed there.
- The full grid (`sim/results/full-grid.ndjson`, 10,440 rows) put the t interval below its criterion in 19 cells
  with 30 tasks, pass rate 0.85 and 3 or 5 trials (9,084 to 9,257 of 10,000 runs, limit 9,300). This was inside the
  range first given to the t interval. On 2026-12-28 the owner narrowed the range, after seeing the result. The other
  claims held and both negative controls failed.

## Consequences

- A task with several trials gives less information than its trial count suggests, and the reports say so.
- A difference below the detectable difference is not interpreted. "No difference" and "no decision" do not
  show that two configurations are equal.
- A mixed model or a judge model may be shown as a sensitivity table, never as a gate.
