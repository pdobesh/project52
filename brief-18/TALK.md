# Talk

**Title:** Automate or escalate: an error bound that knows when it ends

**State:** draft. The results it needs do not exist yet; the numbers come from `README.md` when they do.

## Abstract

A classifier answers triage tasks. Which answers may go out without a person? We fix six cut-offs from scores without
labels, test them from strict to loose, and stop at the first failure. The hoped-for result: at most one in ten
automated answers is wrong, certified under the stated assumptions on this synthetic data. A planned drill then breaks
an assumption and counts decisions until an audit chart sends everything back to people. In simulation, the obvious way
of choosing a cut-off can miss its target.

## Three figures

`python tools/figures.py` draws them from committed result files; `--check` compares.

1. Error rate against automated share, with the six cut-offs and the line at X
   (`figures/risk-coverage.svg` from `results/detail/calibration-report-v1.json`). Not run.
2. How often naive tuning and the fixed order break the target
   ([`figures/target-breaks.svg`](figures/target-breaks.svg) from `sim/calibrations-v1.json`, `sim`).
3. Swap and alarm in one drill stream and one control stream
   (`figures/drill-streams.svg` from `results/detail/b18-drill.json`). Not run. It shows positions, not the path of
   the audit chart: the result file does not hold the path.

## One failure

Naive tuning: it looks harmless and misses the target in simulation. If the real run brings a failure of our own, that
one replaces it.

## Questions to expect

| Question | Short answer | README |
|---|---|---|
| What exactly is certified, and what does it need? | An average error rate over calibration sets; independent tasks from one distribution, one look, the same model and rules | 5, 8 |
| Why not take the cut-off that looks best? | It picks lucky noise; the fixed order lets only the first bad cut-off do harm | 3 |
| What can 200 labels certify, and what can 800? | The planning table | 3 |
| Why read the holdout once? | After one look it can steer the next choice | 5, Holdout |
| The fault mix changes. Who notices, and when? | The audit chart, after some audited decisions; the ones in between are already sent | 5, Shift drill |

**Venue:** not chosen; the owner decides.
**Deadline:** not known.
