# Talk

**Title:** Measuring the measurement: checking evaluation methods before trusting an agent score

**Abstract** (at most 100 words):
Agent comparisons often rest on a few dozen tasks. We show how to state the detectable difference before the
run, use the task as the unit, stop early without inflating false positives, and test the statistical methods
themselves by simulation. Two common shortcuts are kept as negative controls: a Wilson interval over pooled
trials and a test repeated after every task. Both fail in the simulation grid, and one of our
own claims did too. All data is synthetic; the live comparison is not run yet.

**Three figures**
1. Detectable difference by number of tasks and disagreement (numbers in the README, first table; not drawn).
2. Coverage by method against pass rate, with the two negative controls (data in `sim/results/`; not drawn).
3. The path of the e-value over the planned task order (waits for the live run; not drawn).

**One failure:** the brief's power of 0.47 for a gain of 10 points holds only at a disagreement of 0.32, not at
the design point of 0.35.

**Venue:** not chosen. **Deadline:** none set.
