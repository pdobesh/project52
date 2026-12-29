# Talk

**Title:** Measuring the measurement: checking evaluation methods before trusting an agent score

**Abstract** (at most 100 words):
Agent comparisons often rest on a few dozen tasks. We state the detectable difference before the run, use the
task as the unit, stop early without inflating false positives, and test the statistical methods by
simulation. Two common shortcuts, kept as negative controls, fail there, and so did one of our own claims. In
the live comparison a longer prompt did not beat a short one, and a rule set without a model did no worse. All
data is synthetic.

**Three figures**
1. Detectable difference by number of tasks and disagreement (`figures/detectable.svg`; numbers in the README, first table).
2. Coverage by method against pass rate, with a wrong method as the negative control (`figures/coverage.svg`).
3. The path of the evidence over the planned task order, to the stop (`figures/evalue.svg`).

The figures are drawn by `python -m analysis.figures`.

**One failure:** the brief's power of 0.47 for a gain of 10 points holds only at a disagreement of 0.32, not at
the design point of 0.35.

**Venue:** not chosen. **Deadline:** none set.
