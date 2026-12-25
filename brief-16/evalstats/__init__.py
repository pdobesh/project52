"""Statistics for paired evaluations. The unit is the task, never the trial.

Forms for many calls (arrays in, arrays out, same numbers as the scalar function):

    cp_interval             cp_interval_many(k, n)
    wilson_interval         wilson_interval_many(k, n)
    t_interval              t_interval_many(means)                   means[run, task]
    beta_binomial_interval  beta_binomial_interval_many(passes, m)   passes[run, task], m trials each
    mcnemar_exact_p         mcnemar_exact_p_many(b, c)
    paired_t                paired_t_many(diffs)                     diffs[run, task]
    sign_flip_p             sign_flip_p_many(pass_diffs, m)          integer pass-count differences
    noninferiority_bound    noninferiority_bound_many(diffs)
    decide                  decide_many(b, c, n_tasks)               index into DECISIONS

The scalar cp_interval, cp_bound, mcnemar_exact_p and min_passes are cached as well.
Trial rows go through evalstats.rows: rows without a task key, and intervals over pooled trials,
raise an error there.
"""

from .pairs import (
    PairedT,
    binom_cdf,
    detectable_difference,
    mcnemar_exact_p,
    mcnemar_exact_p_many,
    mcnemar_power,
    noninferiority_bound,
    noninferiority_bound_many,
    paired_t,
    paired_t_many,
    sign_flip_p,
    sign_flip_p_many,
)
from .rates import (
    beta_binomial_interval,
    beta_binomial_interval_many,
    cp_bound,
    cp_interval,
    cp_interval_many,
    design_effect,
    icc,
    min_passes,
    t_interval,
    t_interval_many,
    wilson_interval,
    wilson_interval_many,
)
from .rows import (
    MissingTaskKey,
    PooledTrialsError,
    discordant_counts,
    paired_differences,
    rate_interval,
    task_outcomes,
)
from .stopping import DECISIONS, decide, decide_many, e_value, futility

__all__ = [
    "DECISIONS",
    "MissingTaskKey",
    "PairedT",
    "PooledTrialsError",
    "beta_binomial_interval",
    "beta_binomial_interval_many",
    "binom_cdf",
    "cp_bound",
    "cp_interval",
    "cp_interval_many",
    "decide",
    "decide_many",
    "design_effect",
    "detectable_difference",
    "discordant_counts",
    "e_value",
    "futility",
    "icc",
    "mcnemar_exact_p",
    "mcnemar_exact_p_many",
    "mcnemar_power",
    "min_passes",
    "noninferiority_bound",
    "noninferiority_bound_many",
    "paired_differences",
    "paired_t",
    "paired_t_many",
    "rate_interval",
    "sign_flip_p",
    "sign_flip_p_many",
    "t_interval",
    "t_interval_many",
    "task_outcomes",
    "wilson_interval",
    "wilson_interval_many",
]
