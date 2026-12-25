"""Pure detector functions: two-sample KS, two chi-square tests, two CUSUM charts and PSI.

No files, clock or randomness. Sums of floats go through ``math.fsum``, so that a result does
not depend on the instruction set of the processor.
"""

import math

import numpy as np
from scipy.stats import chi2, kstwo

P_FLOOR = 1e-300
MIN_EXPECTED = 5.0
OTHER = "__other__"


def surprise(p_value: float) -> float:
    """``-ln p`` with p cut off at 1e-300: the statistic compared with a test limit."""
    return -math.log(max(p_value, P_FLOOR))


def ks_statistic(reference_sorted, values) -> float:
    """Two-sample KS distance with both distribution functions continuous from the right.

    Counted in integers as max |i*N - j*n| / (n*N), so ties (zeros) do no harm.
    """
    ref = np.asarray(reference_sorted, dtype=np.float64)
    batch = np.sort(np.asarray(values, dtype=np.float64))
    n, m = len(batch), len(ref)
    if n == 0 or m == 0:
        raise ValueError("KS needs two non-empty samples")
    # The batch function only steps at batch values: the largest positive difference is at
    # such a value, the largest negative one just below it.
    i_right = np.searchsorted(batch, batch, side="right").astype(np.int64)
    i_left = np.searchsorted(batch, batch, side="left").astype(np.int64)
    j_right = np.searchsorted(ref, batch, side="right").astype(np.int64)
    j_left = np.searchsorted(ref, batch, side="left").astype(np.int64)
    above = int(np.max(i_right * m - j_right * n))
    below = int(np.max(j_left * n - i_left * m))
    return max(above, below, 0) / (n * m)


def ks_p_value(distance: float, n: int, n_reference: int) -> float:
    """Asymptotic two-sample p-value, as ``scipy.stats.ks_2samp(method="asymp")``."""
    size = round(n * n_reference / (n + n_reference))
    return float(min(1.0, max(0.0, kstwo.sf(distance, max(size, 1)))))


def ks_test(reference_sorted, values) -> tuple:
    distance = ks_statistic(reference_sorted, values)
    return distance, ks_p_value(distance, len(values), len(reference_sorted))


def merge_cells(batch_counts: dict, reference_counts: dict) -> list:
    """Cells of a mix test as (name, batch count, reference count).

    Merging depends only on the reference and the batch size, never on the batch content:
    a category expecting fewer than 5 rows joins ``__other__``, which also takes unknown
    and missing categories; a non-empty ``__other__`` below 5 takes the smallest remaining
    category (ties: alphabetically first).
    """
    n = sum(batch_counts.values())
    total = sum(reference_counts.values())
    if n <= 0 or total <= 0:
        raise ValueError("a mix test needs a non-empty batch and reference")
    kept, other_ref = {}, 0
    for name, count in reference_counts.items():
        if n * count / total < MIN_EXPECTED:
            other_ref += count
        else:
            kept[name] = count
    other_batch = n - sum(batch_counts.get(name, 0) for name in kept)
    if other_batch > 0 or other_ref > 0:
        while kept and n * other_ref / total < MIN_EXPECTED:
            name = min(kept, key=lambda key: (kept[key], key))
            other_ref += kept.pop(name)
            other_batch += batch_counts.get(name, 0)
    cells = [(name, batch_counts.get(name, 0), kept[name]) for name in sorted(kept)]
    if other_batch > 0 or other_ref > 0:
        cells.append((OTHER, other_batch, other_ref))
    return cells


def chi2_mix(batch_counts: dict, reference_counts: dict) -> tuple:
    """Homogeneity test of the 2 x K table (batch, reference) without correction."""
    cells = merge_cells(batch_counts, reference_counts)
    if len(cells) < 2:
        return 0.0, 1.0
    rows = (sum(c[1] for c in cells), sum(c[2] for c in cells))
    total = rows[0] + rows[1]
    terms = []
    for _, in_batch, in_reference in cells:
        column = in_batch + in_reference
        for observed, row in ((in_batch, rows[0]), (in_reference, rows[1])):
            expected = row * column / total
            terms.append((observed - expected) ** 2 / expected)
    statistic = math.fsum(terms)
    return statistic, float(chi2.sf(statistic, len(cells) - 1))


def chi2_share(observed: int, trials: int, reference_share: float) -> tuple:
    """One-sample test of a share against max(reference share, 5/trials), 1 degree of freedom."""
    if trials <= 0:
        raise ValueError("trials must be positive")
    p0 = max(reference_share, MIN_EXPECTED / trials)
    if p0 >= 1.0:
        return 0.0, 1.0
    excess = observed - trials * p0
    statistic = excess**2 / (trials * p0) + excess**2 / (trials * (1.0 - p0))
    return statistic, float(chi2.sf(statistic, 1))


def standardised_mean(values, mean: float, sd: float) -> float:
    """``(batch mean - mean) * sqrt(n) / sd``."""
    n = len(values)
    return (math.fsum(values) / n - mean) * math.sqrt(n) / sd


def cusum_step(s_plus: float, s_minus: float, z: float, k: float) -> tuple:
    """One step of the two-sided CUSUM."""
    return (
        max(0.0, math.fsum((s_plus, z, -k))),
        max(0.0, math.fsum((s_minus, -z, -k))),
    )


def bernoulli_weights(p0: float, p1: float) -> tuple:
    """Log-likelihood increments for one error and for one correct answer."""
    if not 0.0 < p0 < p1 < 1.0:
        raise ValueError("need 0 < p0 < p1 < 1")
    return math.log(p1 / p0), math.log((1.0 - p1) / (1.0 - p0))


def bernoulli_cusum_step(s: float, errors: int, rows: int, p0: float, p1: float) -> float:
    """Add one labelled batch at once; no reset and no comparison inside the batch."""
    a, b = bernoulli_weights(p0, p1)
    return max(0.0, math.fsum((s, errors * a, (rows - errors) * b)))


def decile_edges(reference_sorted) -> np.ndarray:
    """Values with rank ceil(j*N/10), j = 1..9; equal edges merged."""
    ref = np.asarray(reference_sorted, dtype=np.float64)
    ranks = [(j * len(ref) + 9) // 10 for j in range(1, 10)]
    return np.unique(ref[[rank - 1 for rank in ranks]])


def bin_counts(edges, values) -> list:
    """Counts in bins closed on the right, the outer two open."""
    index = np.searchsorted(edges, np.asarray(values, dtype=np.float64), side="left")
    return np.bincount(index, minlength=len(edges) + 1).tolist()


def psi(batch_counts, reference_counts) -> float:
    """``sum (q - r) ln(q/r)``; a zero count is replaced by 0.5, nothing is renormalised."""
    n, total = sum(batch_counts), sum(reference_counts)
    if n <= 0 or total <= 0:
        raise ValueError("PSI needs a non-empty batch and reference")
    terms = []
    for in_batch, in_reference in zip(batch_counts, reference_counts, strict=True):
        q = (in_batch or 0.5) / n
        r = (in_reference or 0.5) / total
        terms.append((q - r) * math.log(q / r))
    return math.fsum(terms)
