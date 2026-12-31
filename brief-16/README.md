# Brief 16: evaluation science for agents and models

State on 2026-12-31:

- The bootstrap roles and the base stack are applied. They stay up until April 2027, so that the raw records of the live
  runs can still be checked against the results in Git. The stacks of Briefs 17 to 20 are removed. Two waves of probe calls ran
  (`handover/probe/wave-1-2026-12-26.json`, `wave-2-2026-12-28.json`).
- The analysis plan is tagged (`plan-b16-v1`). The pilot, the primary comparison and the A/A run are done
  (`results/`): **prompt B did not beat prompt A** (93 of 160 tasks each, decision `no_difference`).
- The holdout split of `triage-v1` is frozen (2026-12-28). Brief 18 read it once (`brief-18/`); nothing here scored it.
- The full simulation grid is committed (`sim/results/full-grid.ndjson`).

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
and 0.90; the pilot does not support that (see Live comparison).

The primary comparison, its stopping rule and its limits are in `plan/analysis-plan-v1.yaml`. It was tagged
as `plan-b16-v1` before the first call of the pilot. At the design point (A 0.60, B 0.75, disagreement 0.35, an assumption of the brief) an exact calculation and a simulation (`plan/stopping_oc.py`) give a
false-positive rate of 0.018, power 0.83 and a mean of 104 tasks when B is better, 74 when it is not. For a
gain of 10 points the power is 0.42 at 0.35 and 0.47 at a disagreement of 0.32. The simulator's latent model
gives a disagreement of 0.318 at pass rates of 0.60 and 0.75 and a task correlation `rho_T` of 0.5, not 0.35.

## Baseline

A fixed rule set without a model (`labsim.triage_rules`) stands beside both prompts. In the live comparison it passed
101 of the 160 tasks used (exact 95% interval 0.55 to 0.71) and 125 of all 200 test tasks (0.55 to 0.69), against
93 of 160 for each prompt (0.50 to 0.66). This is outside the primary comparison and no difference is claimed. On the frozen set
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

Source: `measured`. Amazon Nova Lite, 2026-12-28, plan `plan-b16-v1`. Printed by `analysis/planned.py`
(`results/b16-*.analysis.json`); intervals: `cp_interval`, 95%, over tasks.

|Tasks used of 200|Only B correct|Only A correct|E|Decision|Calls|
|---|---|---|---|---|---|
|160|13|13|0.24|`no_difference`|320|

|Arm|Passed k of n tasks|95% interval|Unparsable answers|USD per task|
|---|---|---|---|---|
|A|93 of 160|0.50 to 0.66|1 of 160|0.000023|
|B|93 of 160|0.50 to 0.66|6 of 160|0.000040|

The difference B - A is 0.0 points (t interval -6.3 to 6.3, descriptive and biased by the early stop).
`no_difference` does not show that the prompts are equal; a difference below 15 points is not interpreted.

**A/A run** (prompt A twice, 200 tasks): the two answers differ on 3 tasks (0.003 to 0.043). The stopping rule,
replayed on the second run against the first, decided nothing (`no_decision`), as a negative control should.

**Pilot** (development split, 60 tasks, 3 trials per arm; estimates only): the arms disagree on a share of 0.11
(t interval 0.04 to 0.17), far below the 0.35 assumed for the design point. The correlation between trials of one task is
0.98 for A and 0.87 for B, so repeated trials add little: the brief's expectation that three trials lift the power to
0.64 to 0.90 is not supported here. B gave 20 unparsable answers of 180, A none.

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

No bill was read. 1,084 live calls of the cap of 2,000, probe included. The token cost of the pilot, the comparison and
the A/A run comes to about 0.03 USD (cost per task times tasks, `results/b16-*.analysis.json`; third-party token
prices). Estimate, not measured: about 0.30 USD a month for the base stack (`infra/16-base/README.md`, list prices from
memory).

## Failures

- The brief gives a power of 0.47 for a gain of 10 points without its disagreement. At the design point it is
  0.42.
- The brief gives 0.19 for the two-sided power on 30 tasks. The exact value is 0.185.
- The plan file repeats the power of 0.82 of the brief for the design point. The exact calculation gives 0.826.
- In the small grid the beta-binomial interval covered 1,904 to 1,916 of 2,000 runs at pass rates 0.90 and 0.95, below
  the 0.96 to 0.97 of the brief (exact 95% intervals from 0.942 to 0.966).
- At the same rates the t interval covered 1,802 to 1,874 of 2,000 runs; the brief expects 0.88 to 0.92.
- The Wilson control covered more than the 0.83 to 0.87 of the brief in 7 of 8 small cells. It still fails.
- The full grid failed the claim of the t interval as first stated (pass rate up to 0.85) in 19 cells: 30 tasks,
  rate 0.85, 3 or 5 trials, covered 9,084 to 9,257 of 10,000 runs, limit 9,300. After seeing this, the owner narrowed
  the range at 0.85 to 60 tasks or more (2026-12-28). The narrowed claim is post hoc, not pre-specified.
- The primary comparison found no gain of prompt B. B gave more unparsable answers than A (6 of 160 against 1 of 160).
- The design point assumed a disagreement of 0.35 between the arms; the pilot measured a share of 0.11.
- `evals-live.yml` stopped at the credentials step on 2026-12-26, before the bootstrap (run 51940205796).
- The second probe wave ran under the owner's console role, not the operator role, so its test of the conditional
  write was refused by the bucket policy and shows nothing about it.
- Nova Lite refused `logprobs` with a `ValidationException`.
- The result rows were pulled from the bucket under the read-only identity, not the operator role of the plan.

## What it does not show

- Nothing about any agent, or about another model, task set or prompt: one model, synthetic tasks, two prompts.
- `no_difference` does not show that the two prompts are equal.
- Nothing about users, traffic or production. The data is synthetic.
- Prompt B explains the measurements in a way close to how the generator makes them. Even so it did not help here,
  and the finding holds for this synthetic set only.
- The rights of the roles were compared with the templates once (`handover/bootstrap-check-2026-12-29.txt`), not watched
  over time.
- No call over the cap was refused on AWS: that is covered by tests with a fake only.
- The holdout is frozen and not scored by anything here.
- The quotas and service lists of the probe wave are one reading of one day.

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
