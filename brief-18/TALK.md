# Talk

**Title:** Automate or escalate: an error bound that knows when it ends

**State:** draft. The certificate and the one holdout read are done; the shift drill is not yet run live.

## Abstract

Which answers of a triage classifier may go out without a person? We fixed six cut-offs from scores without labels and
tested them from strict to loose. The target: at most one in ten automated answers wrong. The strictest cut-off failed,
with 13 errors in 171 automated tasks of 800, so nothing was certified and every task is escalated. A single read of
the holdout scored the model alone: 738 of 1,000 correct. The data is synthetic. A drill that breaks an assumption is
planned and not yet run live.

## Three figures

`python tools/figures.py` draws them from committed result files; `--check` compares.

1. Error rate against automated share on the 800 calibration tasks, with the six cut-offs and the target line
   ([`figures/risk-coverage.svg`](figures/risk-coverage.svg) from `results/detail/calibration-report-v1.json`,
   `measured`).
2. How often naive tuning and the fixed order break the target
   ([`figures/target-breaks.svg`](figures/target-breaks.svg) from `sim/calibrations-v1.json`, `sim`).
3. **Missing:** swap and alarm in one drill stream and one control stream. `figures/drill-streams.svg` does not exist,
   because `results/detail/b18-drill.json` does not exist: the drill has not run. It would show positions, not the path
   of the audit chart, which the result file does not hold.

## One failure

The certificate certified nothing. The first cut-off automated 171 of 800 calibration tasks with 13 errors; its exact
upper bound is 0.118, above the target of 0.10 (`results/certificate-v1.json`). The fixed order stopped there, so the
five looser cut-offs were not tested. Naive tuning on the same labels would have taken the second cut-off, with 22
errors in 243: a choice that carries no bound.

## Questions to expect

| Question | Short answer | README |
|---|---|---|
| What exactly is certified, and what does it need? | Here nothing. A certificate would be about an average error rate over calibration sets: independent tasks from one distribution, one look, the same model and rules | 5, 8 |
| Why not take the cut-off that looks best? | It picks lucky noise; the fixed order lets only the first bad cut-off do harm | 3 |
| What can 200 labels certify, and what can 800? | The planning table | 3 |
| Why read the holdout once? | After one look it can steer the next choice | 5, Holdout |
| The fault mix changes. Who notices, and when? | By design the audit chart, after some audited decisions; not yet run live | 5, Shift drill |

**Venue:** open; the owner decides. `brief-17/TALK.md` names a venue for the talk of Brief 17; nothing says it is also
this talk's venue.
**Deadline:** open; the owner decides.
