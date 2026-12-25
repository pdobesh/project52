"""Scenarios and constants of the calibration simulation.

Accuracy is the share of correct answers. AUROC says how well the score separates correct from
wrong answers. The scores are N(d, 1) for correct and N(0, 1) for wrong answers.
"""

from dataclasses import dataclass

ROOT_SEED = 20270101
RUNS = 10_000
# Runs per generator. Part of the seed path: a change of this number changes every result.
BLOCK = 2_000
DELTA = 0.05
TARGETS = (0.20, 0.35, 0.50, 0.65, 0.80, 0.95)
N_GOLDEN = 200
N_HOLDOUT = 1_000

# golden: the cut-offs come from 200 fresh unlabelled scores in every run, as in the real procedure.
# fixed:  the cut-offs are the exact quantiles of the population.
MODES = ("golden", "fixed")


@dataclass(frozen=True)
class Scenario:
    scenario_id: str
    accuracy: float
    auroc: float
    n_tasks: int
    x: float
    modes: tuple = MODES


SCENARIOS = (
    Scenario("s1", 0.85, 0.85, 800, 0.10),
    Scenario("s2", 0.85, 0.85, 800, 0.05),
    Scenario("s3", 0.78, 0.80, 800, 0.10),
    Scenario("s4", 0.78, 0.80, 800, 0.05),
    Scenario("s5", 0.85, 0.85, 200, 0.10),
    # The LLM leg of step 13, with a normal score instead of the count of agreeing samples.
    Scenario("s6", 0.70, 0.73, 200, 0.10),
)

# In s7 the true error of this cut-off (index from 0) lies just above X. That is where a violation
# is most likely, so it tests the guarantee harder than s1 to s6. Its accuracy is solved for.
BOUNDARY_ID = "s7"
BOUNDARY_CUTOFF = 4
BOUNDARY_AUROC = 0.85
BOUNDARY_N = 800
BOUNDARY_X = 0.10
