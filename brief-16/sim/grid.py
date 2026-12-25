"""The cells of the study: what is simulated, never what came out."""

import re
from dataclasses import dataclass

from labsim import evalruns
from labsim.core import rng_for

ROOT_SEED = 20270101
STUDY_ID = "sim-study-v1"
# Every block of runs has its own generator, so a restart repeats whole cells and the first 2,000 runs
# of a full cell are the 2,000 runs of the small grid.
BLOCK_RUNS = 2_000
RUNS = {"small": 2_000, "full": 10_000}

TASKS = (30, 60, 100, 200)
TRIALS = (1, 3, 5)
RATES = (30, 60, 85, 90, 95)  # percent, configuration A
RHO_T = (30, 50, 70)  # percent
RHO_I = (0, 20)  # percent
DIFFS = (0, 5, 10, 15, 20)  # points, B minus A
TOP_RATE = 95

LATENT, LOGISTIC, MIXTURE = "latent_normal", "logistic_normal", "mixture"


@dataclass(frozen=True)
class Cell:
    """Rates and correlations are whole percents, so that IDs and comparisons are exact."""

    model: str
    tasks: int
    trials: int
    rate: int
    diff: int
    rho_t: int | None = None
    rho_i: int | None = None

    @property
    def cell_id(self):
        text = f"{self.model}-n{self.tasks}-m{self.trials}-p{self.rate}-d{self.diff}"
        return text if self.rho_t is None else f"{text}-rt{self.rho_t}-ri{self.rho_i}"

    @property
    def rates(self):
        return (self.rate / 100, (self.rate + self.diff) / 100)


_CELL_ID = re.compile(r"([a-z_]+)-n(\d+)-m(\d+)-p(\d+)-d(\d+)(?:-rt(\d+)-ri(\d+))?")


def parse_cell(cell_id):
    match = _CELL_ID.fullmatch(cell_id)
    if not match:
        raise ValueError(f"not a cell ID: {cell_id!r}")
    model, *numbers = match.groups()
    return Cell(model, *(None if n is None else int(n) for n in numbers))


def full_grid():
    cells = [
        Cell(LATENT, n, m, p, d, rt, ri)
        for n in TASKS for m in TRIALS for p in RATES for d in DIFFS if p + d <= TOP_RATE
        for rt in RHO_T for ri in RHO_I
    ]
    cells += [Cell(model, n, 3, p, 0) for model in (LOGISTIC, MIXTURE) for n in (30, 100) for p in (60, 90)]
    return cells


def small_grid():
    return [
        Cell(LATENT, n, 3, p, d, 50, 0)
        for n in (30, 100) for p, d in ((60, 0), (90, 0), (95, 0), (60, 15))
    ]


def cells_of(grid):
    return {"small": small_grid, "full": full_grid}[grid]()


def simulate_block(cell, block, runs):
    """Outcomes of one block, bool of shape (runs, 2, tasks, trials); configuration 0 is A."""
    rng = rng_for(ROOT_SEED, "evalruns", STUDY_ID, cell.cell_id, block)
    shape = (runs, cell.tasks, cell.trials)
    if cell.model == LATENT:
        return evalruns.simulate(rng, *shape, cell.rates, cell.rho_t / 100, cell.rho_i / 100)
    simulate = {LOGISTIC: evalruns.simulate_logistic_normal, MIXTURE: evalruns.simulate_mixture}[cell.model]
    return simulate(rng, *shape, cell.rates)
