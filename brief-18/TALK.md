# Talk

**Title:** Automate or escalate: an error bound that knows when it ends

**State:** draft. The results it needs do not exist yet; the numbers come from `README.md` when they do.

## Abstract

A classifier answers triage tasks. Which answers may go out without a person? We fix six cut-offs before anyone sees a
label, test them from strict to loose, and stop at the first failure. The result is a sentence with a number: at most one
in ten automated answers is wrong, certified under stated assumptions on synthetic data. Then we break an assumption on
purpose, count how many decisions pass before an audit chart notices, and watch the system fall back to people. The talk
also shows how the obvious way of choosing a cut-off quietly misses its target.

## Three figures

1. Error rate against automated share, with the six cut-offs and the line at X (`results/detail/calibration-report-v1.json`).
2. How often naive tuning and the fixed order break the target (`sim/calibrations-v1.json`, `sim`).
3. The audit chart of one drill stream and one control stream, with the swap and the alarm (`results/detail/b18-drill.json`).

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
