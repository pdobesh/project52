# Talk

**Title:** Measuring the measurement: checking evaluation methods before trusting an agent score

**Abstract** (at most 100 words):
Agent comparisons often rest on a few dozen tasks. We state the detectable difference before the run, use the
task as the unit, stop early without inflating false positives, and test the statistical methods by
simulation. Two common shortcuts, kept as negative controls, fail there, and so did one of our own claims. In
the live comparison a longer prompt did not beat a short one, and a rule set without a model did no worse. All
data is synthetic.

**Three figures**
1. Detectable difference by number of tasks and disagreement (numbers in the README, first table; not drawn).
2. Coverage by method against pass rate, with the two negative controls (data in `sim/results/`; not drawn).
3. The path of the e-value over the planned task order (data in `results/`; not drawn).

**One failure:** the brief's power of 0.47 for a gain of 10 points holds only at a disagreement of 0.32, not at
the design point of 0.35.

**Venue:** not chosen. **Deadline:** none set.
