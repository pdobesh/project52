# Brief 16: evaluation science for agents and models

State on 2026-12-28:

- The offline parts are built. The job `brief-16` of `ci.yml` passed on the GitHub runner.
- The bootstrap roles and the base stack are applied. Two waves of probe calls ran
  (`handover/probe/wave-1-2026-12-26.json`, `wave-2-2026-12-28.json`).
- One live run: the suite `b16-probe`, 4 calls on a made-up incident (GitHub run 52260065691). It is no measurement.
- The task sets are frozen and the prompts approved. The analysis plan is not tagged, the comparison not run.
- The holdout is not frozen.
- The full simulation grid is committed (`sim/results/full-grid.ndjson`).

The sections below say what is missing.

## Problem

Two configurations of an agent or a model differ by some points on a handful of tasks. Whether that is a real
difference depends on the number of tasks, how often the two disagree, and how the trials of one task are
counted. The lab needs one way to measure, and that way has to be measured too.

## Decision

The task is the unit. Intervals and tests work on one value per task. One comparison is primary, under a plan
that is pre-specified, hashed and tagged before the first call, with a stopping rule in place of peeking. The
methods are checked by simulation before they are used. Reasons: `docs/adr/0001-unit-and-primary-analysis.md`.

## Metric and plan before the score

Smallest difference that can be detected, in points (exact McNemar, two-sided 0.05, power 0.80). The columns
are the share of tasks on which the two configurations disagree. Exact calculation, no data: `evalstats.detectable_difference`.

|Tasks|0.2|0.3|0.4|
|---|---|---|---|
|30|none|27.5|32.5|
|60|16.5|20.5|23.5|
|100|13.0|16.0|18.5|
|200|9.5|11.5|13.0|
|300|7.5|9.5|10.5|

For a gain of 10 points at 100 tasks and one trial per task the power is 0.44 at a disagreement of 0.25
(0.54 at 0.2, 0.37 at 0.3, 0.33 at 0.35). The brief expects three trials per task to lift it to between 0.64
and 0.90; that is not verified yet and depends on what the pilot measures.

The primary comparison, its stopping rule and its limits are in `plan/analysis-plan-v1.yaml`. It is a draft
until it is tagged: the prompts are approved and the hashes of the task set and of the rules are filled in. At the design point (A 0.60, B 0.75, disagreement 0.35, an assumption of the brief) an exact calculation and a simulation (`plan/stopping_oc.py`) give a
false-positive rate of 0.018, power 0.83 and a mean of 104 tasks when B is better, 74 when it is not. For a
gain of 10 points the power is 0.42 at 0.35 and 0.47 at a disagreement of 0.32. The simulator's latent model
gives a disagreement of 0.318 at pass rates of 0.60 and 0.75 and a task correlation `rho_T` of 0.5, not 0.35.

## Baseline

A fixed rule set without a model (`labsim.triage_rules`) stands beside both prompts. On the frozen set
`triage-llm-v1` it fails on 75 of 200 test tasks (exact 95% interval 0.31 to 0.45; source `sim`, `rules_check` in its `dgp.yaml`), by construction of
the synthetic data.

## Counts with intervals

### Simulation

Source: `sim`. **Full grid:** 1,160 cells, 10,000 runs per cell, 10,440 rows, produced at commit `8d0f192`
(`python -m sim check sim/results/full-grid.ndjson`; table: `python -m sim table` on the same file). With the range of
`t_interval` narrowed after the result (see Failures) no method that claims 0.95 is below the rule in its range (4 cells
fall short of 0.93 only within the Monte Carlo error) and both negative controls fail. **Small grid** (8 cells, 2,000 runs per cell): 72 rows, `python -m sim small`.
In it every method that claims 0.95 reached 0.93 in its stated range and both negative controls failed:

- Wilson interval over pooled trials covered 1,713 to 1,831 of 2,000 runs in the 8 cells (exact 95% intervals of these
  two shares: 0.84 to 0.87 and 0.90 to 0.93).
- The exact test repeated after every task made 283 false positives of 2,000 (100 tasks, rate 0.6; exact 95%
  interval 0.13 to 0.16).

### Live comparison

Source: `measured`. Not run.

|Tasks used of 200|Only B correct|Only A correct|E|Decision|Calls|USD per task|
|---|---|---|---|---|---|---|
|not run|not run|not run|not run|not run|0|not run|

### Real sets

Source: `real`. Brief 5 only; Brief 10 is not in this set yet. Printed by `analysis/reanalysis.py`; interval:
`cp_interval`, 95%.

|Configuration|Passed k of n tasks|95% interval|Design effect|Detectable difference, points|
|---|---|---|---|---|
|Brief 5, rules|15 of 15|0.78 to 1.00|one trial per task|baseline|
|Brief 5, single-shot|7 of 15|0.21 to 0.73|2.15|50.5|
|Brief 5, tool|6 of 15|0.16 to 0.68|2.43|54.0|

A task passes when more than half of its trials are correct. The detectable difference uses the observed share
of differing tasks, so it is computed after the fact. Counting the trials of single-shot as independent would
give 24 of 45 (0.39 to 0.67) for single-shot and 15 of 45 (0.21 to 0.48) for tool
(`wilson_interval`): this is the wrong method and is shown only as such. Single-shot differs from the rules on 8 of 15
tasks, tool on 9 of 15.

The simulation tests the methods, not the agent. Rates hold for labsim v1 or the named set. The unit is the
task. A difference below the detectable difference is not interpreted.

## Cost

No bill was read. The live calls so far: 4 probe calls. Estimates, none measured: about 1.5 USD for all live calls of
the brief (cap 3 USD, third-party token prices) and about 0.30 USD a month for the base stack
(`infra/16-base/README.md`, list prices from memory).

## One run command

In WSL bash, from the repository root, in an activated Python 3.12 environment with the locked dependencies of
`brief-16/requirements.txt`:

```bash
cd brief-16 && bash ci/offline.sh
```

## AI assistance

The code, tests, documents and this README were written by Claude (Claude Code) in sessions with subagents,
from the owner's brief and decisions. What the owner reviewed is recorded in `DECISIONS.md`.

## Where things are

|Path|Content|
|---|---|
|`contracts/`|schemas, golden statistics cases, live-call contract|
|`labsim/`, `fixtures/labsim/v1/`|seeded simulator and task-set candidates|
|`evalstats/`|intervals, paired tests, detectable difference, stopping rule, report|
|`evalqueue/`, `evals/`, `plan/`|queue for live calls, prompts and suites, analysis plan|
|`sim/`|simulation study (ADEMP card)|
|`bootstrap/`, `infra/16-base/`, `ops/`|roles, base stack, teardown|
|`ci/`, `tools/`, `probe.yaml`|checks, probe, result download|
|`site/`, `../docs/site/`|static results page|
