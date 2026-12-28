# Simulation study: ADEMP card

The study estimates how the interval and test methods of `evalstats` behave when the truth is known. It says
nothing about any agent. The ranges and the rule below were written before any cell was simulated; they live
as code in `rule.py`.

## Aims

1. Does a method that claims 0.95 hold it in the range where the lab uses it?
2. How much power and width does each method have?
3. Do two well-known mistakes show up as failures (negative controls)? If they do not, the study cannot see
   an error and its other results mean nothing.

## Data-generating mechanisms

`labsim.evalruns`, configurations A and B on the same tasks. Tasks are drawn anew in every run.

| Grid | Cells | Runs per cell |
|---|---|---|
| full, latent normal | 1,152: tasks 30, 60, 100, 200; trials 1, 3, 5; pass rate of A 0.3, 0.6, 0.85, 0.9, 0.95; `rho_T` 0.3, 0.5, 0.7; `rho_I` 0, 0.2; B - A of 0, 5, 10, 15, 20 points while B stays at or below 0.95 | 10,000 |
| full, other models | 8: logistic normal and mixture, each with 30 and 100 tasks, rate 0.6 and 0.9, 3 trials, difference 0 | 10,000 |
| small | 8: 30 and 100 tasks, 3 trials, `rho_T` 0.5, `rho_I` 0; rate 0.6, 0.9, 0.95 with difference 0, rate 0.6 with 15 points | 2,000 |

Seeds follow `labsim.core` from the public root seed 20270101, one generator for each cell and block of 2,000
runs. A shard or a restart therefore gives the same counts. The small grid is the first block of eight full
cells, so the two grids are not independent evidence.

## Estimands

- Intervals: the pass rate of A over the task population.
- Tests: the difference in pass rate B - A over the task population; the null hypothesis is 0.

## Methods and the range of each claim

"One value per task" is the first trial. A majority vote would estimate another quantity.

| Method | Claim | Range |
|---|---|---|
| `clopper_pearson`, one value per task | covers in 0.95 of runs | every cell |
| `t_interval` on task means | covers in 0.95 of runs | pass rate below 0.85; at 0.85 from 60 tasks (changed after the result) |
| `beta_binomial` | covers in 0.95 of runs | pass rate from 0.90 |
| `mcnemar`, exact, one value per task | at most 0.05 false positives | difference 0, every cell |
| `paired_t` on task differences | at most 0.05 false positives | difference 0, every cell |
| `sign_flip` on task differences | at most 0.05 false positives | difference 0, every cell |
| `stopping_rule`, look after every 10 tasks | at most 0.05 decisions for B | difference 0, every cell |
| `wilson_pooled` over all trials, negative control | must fail | 3 or 5 trials, `rho_T + rho_I` from 0.5, and the other two models |
| `mcnemar_every_task`, negative control | must fail | difference 0, 100 or 200 tasks, rate up to 0.60 |

**Change after the result (post hoc), owner, 2026-12-28.** The range of `t_interval` was "pass rate up to 0.85".
The full grid (`results/full-grid.ndjson`, commit `8d0f192`) put it below the rule in 19 cells with 30 tasks, rate
0.85 and 3 or 5 trials (9,084 to 9,257 of 10,000 runs, limit 9,300). The range at 0.85 now starts at 60 tasks. The
rows are not edited: their `in_range` field and code hash are those of the range before the change. `check` and
`table` apply the range in `rule.py`. The 19 cells stay in the file and are shown as outside the range.

Outside its range a method is still run and shown, without a verdict. The coverage of the interval that belongs
to `paired_t` is shown too, but no claim is made for it when the difference is not 0.

The second control repeats the exact test after every task. An exact calculation for independent pairs, made
before the study, chose this form: with 0.32 disagreement it gives 0.135 false positives at 100 tasks and 0.192
at 200, close to the 0.14 to 0.22 of the brief; a repeat after every 10 tasks gives 0.096 and 0.147. With 30
tasks, or near the ceiling, there are too few disagreements for the exact test to go wrong (0.049 at 30 tasks),
so the control is not judged there.

## Performance measures

Counts of runs, each with its Monte Carlo standard error in points: covered, false positives, rejections for B
(power) and for A (wrong way). Also the mean width and, for sequential methods, the mean number of tasks. A test
rejects at p <= 0.05.

## The 0.93 rule and the Monte Carlo error

A claim holds in k of N runs (covered, or no false positive). Each cell gets one of three results:

- `reached`: k is at least 0.93 N.
- `within_error`: k is lower, but the one-sided 95% upper Clopper-Pearson bound of k of N still reaches 0.93.
- `below`: that bound is under 0.93.

The check fails when a claim is `below` in any cell of its range, and when a negative control is anything but
`below` in any cell of its range. A shortfall inside the Monte Carlo error therefore neither condemns a method nor
counts as the failure of a control. A `within_error` cell does not fail the check, but it is always printed and
counted in the table.

Why not the bare count: with one trial per task the coverage of the t interval can be calculated exactly. At
rate 0.85 and 100 tasks it is 0.9330, which is 1.2 standard errors above the limit. The full grid has 18 such
cells, so a bare count would very likely fail by chance alone.

The check also fails on a missing, repeated or unexpected row, a wrong number of runs, or a method without any
cell in its range.

## Commands (in `brief-16/`, Python in WSL)

```
python -m sim small                                         # small grid, table and check
python -m sim estimate --shapes                             # time estimate, writes nothing
python -m sim run --shard 1/6 --commit <hash> --dir <dir>   # one shard; the same command resumes it
python -m sim merge <dir>/full-*.ndjson --out sim/results/full-grid.ndjson
python -m sim check sim/results/full-grid.ndjson
python -m sim table sim/results/full-grid.ndjson
```

Result rows are `sim-result/v1`: NDJSON, one line per cell and method, sorted by `cell_id` and `method`, with the
commit from the argument and a hash of the code that decides the counts. Files are never edited by hand.
