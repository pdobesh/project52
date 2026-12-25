# ADR 0001: the task is the unit, one comparison is primary

Status: proposed (the owner accepts it before the plan is tagged).

## Context

A live comparison asks the same model the same tasks under two prompts. A task may be tried more than once.
The tasks are few (at most 200) and every call counts against a shared quota.

## Decision

1. The unit is the task. Trials of one task are reduced to one value before any interval or test.
2. Primary tests are exact tests on per-task values: exact McNemar for one trial per task, a sign-flip test on
   per-task mean differences for several. Intervals on a rate are Clopper-Pearson on one value per task, the t
   interval on per-task means up to a rate of 0.85 and the beta-binomial posterior above it.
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

## Consequences

- A task with several trials gives less information than its trial count suggests, and the reports say so.
- A difference below the detectable difference is not interpreted. "No difference" and "no decision" do not
  show that two configurations are equal.
- A mixed model or a judge model may be shown as a sensitivity table, never as a gate.
