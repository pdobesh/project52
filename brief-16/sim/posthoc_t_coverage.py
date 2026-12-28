"""POST-HOC: exact coverage of t_interval in the cells with 30 tasks, rate 0.85 and 3 or 5 trials.

Written after a rehearsal of the full grid showed coverage under 0.93 in such cells. It explains that
finding; it is not part of the pre-specified study and changes no criterion, grid, check or result.

    python -m sim.posthoc_t_coverage            (in brief-16/; prints, writes no file)

Data-generating process: that of the grid, labsim.evalruns.simulate, configuration A. A task passes a trial
when z(p) + sqrt(rho_t) u + sqrt(rho_i) w + sqrt(1 - rho_t - rho_i) e > 0. For one configuration u and w
act as one normal task effect, so only rho = rho_t + rho_i matters, and B - A does not matter at all.
Given the effect the trials are independent, so the passes K of a task are a mixture of binomials. The
tasks are independent, so the numbers of tasks with 0, 1, ..., m passes are multinomial. The interval does
not depend on the order of the tasks: the coverage is a finite sum over all these numbers. The only
approximation is the numerical integral over the task effect.

The simulated counts beside it are drawn again with the seeds, the generator and the interval of the grid.
"""

import math
from itertools import combinations_with_replacement

import numpy as np
from scipy.integrate import quad
from scipy.special import bdtr, bdtrc, gammaln, ndtr, ndtri

import evalstats as es

from .grid import BLOCK_RUNS, LATENT, RUNS, cells_of, simulate_block
from .rule import BELOW, MUST_REACH, status

LABEL = "post-hoc"
TASKS = 30
RATE = 85  # percent
TRIALS = (3, 5)
PART = 20_000  # multinomial outcomes scored at once


def cells():
    """The cells of the full grid that the finding is about, one for each rho_t, rho_i and B - A."""
    return [
        c for c in cells_of("full")
        if c.model == LATENT and c.tasks == TASKS and c.rate == RATE and c.trials in TRIALS
    ]


def pass_count_probabilities(trials, rate, rho):
    """P(K = 0..trials) of one task; rate = P(one trial passes), rho = rho_t + rho_i below 1."""
    if not (0 < rate < 1 and 0 <= rho < 1):
        raise ValueError(f"need 0 < rate < 1 and 0 <= rho < 1, got {rate}, {rho}")
    z, between, within = ndtri(rate), math.sqrt(rho), math.sqrt(1 - rho)

    def density(u, k):
        p = ndtr((z + between * u) / within)
        return math.comb(trials, k) * p**k * (1 - p) ** (trials - k) * math.exp(-u * u / 2)

    # Beyond 12 standard deviations the normal density adds nothing at double precision.
    return np.array([
        quad(density, -12, 12, args=(k,), epsabs=1e-13, epsrel=1e-13, limit=200)[0]
        for k in range(trials + 1)
    ]) / math.sqrt(2 * math.pi)


def exact_coverage(tasks, trials, rate, rho):
    """P(the t interval of evalstats on the task means contains the rate)."""
    log_q = np.log(pass_count_probabilities(trials, rate, rho))
    # Every multiset of pass counts once, each row in ascending order.
    outcomes = np.fromiter(
        (k for row in combinations_with_replacement(range(trials + 1), tasks) for k in row), dtype=np.int8
    ).reshape(-1, tasks)
    total = covered = 0.0
    for start in range(0, len(outcomes), PART):
        part = outcomes[start : start + PART]
        numbers = np.stack([(part == k).sum(axis=1) for k in range(trials + 1)], axis=1)
        chance = np.exp(gammaln(tasks + 1) - gammaln(numbers + 1).sum(axis=1) + numbers @ log_q)
        lo, hi = es.t_interval_many(part / trials)
        total += chance.sum()
        covered += chance[(lo <= rate) & (rate <= hi)].sum()
    if abs(total - 1) > 1e-8:
        raise ArithmeticError(f"the probabilities of all outcomes add to {total}, not 1")
    return float(covered)


def simulated_covered_k(cell, runs):
    """covered_k of t_interval as the grid counts it, without the other methods."""
    k = 0
    for block, start in enumerate(range(0, runs, BLOCK_RUNS)):
        passed = simulate_block(cell, block, min(BLOCK_RUNS, runs - start))
        lo, hi = es.t_interval_many(passed[:, 0].sum(axis=2) / cell.trials)
        k += int(((lo <= cell.rates[0]) & (cell.rates[0] <= hi)).sum())
    return k


def compare(cell_list, runs):
    """One row per cell: the exact coverage, the count of the grid and the distance between them."""
    known, rows = {}, []
    for cell in cell_list:
        key = (cell.trials, cell.rho_t + cell.rho_i)  # percent, so that equal sums are equal
        if key not in known:
            known[key] = exact_coverage(cell.tasks, cell.trials, cell.rate / 100, key[1] / 100)
        exact, k = known[key], simulated_covered_k(cell, runs)
        # Two-sided exact binomial test of the simulated count against the exact coverage.
        p_value = min(1.0, 2 * min(bdtr(k, runs, exact), bdtrc(k - 1, runs, exact) if k else 1.0))
        rows.append({
            "label": LABEL, "cell_id": cell.cell_id, "trials": cell.trials, "rho": key[1] / 100,
            "exact": exact, "covered_k": k, "runs": runs, "status": status(k, runs),
            "z": (k - runs * exact) / math.sqrt(runs * exact * (1 - exact)), "p_value": float(p_value),
        })
    return rows


def report(rows):
    """Text of the comparison: one line per distinct exact value, then the agreement over all cells."""
    runs = rows[0]["runs"]
    lines = [
        f"POST-HOC analysis, source: sim. t_interval, {TASKS} tasks, pass rate {RATE / 100:.2f}, "
        f"{runs:,} runs per cell, limit {MUST_REACH}. Not part of the pre-specified study.",
        "",
        f"| trials | rho_t + rho_i | exact coverage | expected k of {runs:,} | cells | simulated k, lowest to "
        f"highest | cells judged below {MUST_REACH} |",
        "|---|---|---|---|---|---|---|",
    ]
    groups = {}
    for row in rows:
        groups.setdefault((row["trials"], row["rho"]), []).append(row)
    for (trials, rho), group in sorted(groups.items()):
        counts = [row["covered_k"] for row in group]
        lines.append(
            f"| {trials} | {rho:.1f} | {group[0]['exact']:.5f} | {runs * group[0]['exact']:,.0f} | "
            f"{len(group)} | {min(counts):,} to {max(counts):,} | "
            f"{sum(row['status'] == BELOW for row in group)} of {len(group)} |"
        )
    below = [row for row in rows if row["status"] == BELOW]
    short = sum(row["exact"] < MUST_REACH for row in rows)
    lines += ["", f"Exact coverage is under {MUST_REACH} in {short} of {len(rows)} cells."]
    if below:
        counts = [row["covered_k"] for row in below]
        lines.append(f"Simulation judges {len(below)} of {len(rows)} cells below {MUST_REACH}, with "
                     f"{min(counts):,} to {max(counts):,} of {runs:,} runs covered.")
    zs = np.array([row["z"] for row in rows])
    lines.append(
        f"Agreement over all {len(rows)} cells (independent seeds): mean z {zs.mean():+.2f}, sum of z^2 "
        f"{(zs**2).sum():.1f} for {len(rows)} cells, largest |z| {np.abs(zs).max():.2f}, smallest two-sided "
        f"binomial p {min(row['p_value'] for row in rows):.3f} (not adjusted for {len(rows)} looks)."
    )
    return "\n".join(lines)


def main():
    print(report(compare(cells(), RUNS["full"])))


if __name__ == "__main__":
    main()
