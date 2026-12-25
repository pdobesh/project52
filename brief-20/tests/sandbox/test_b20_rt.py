"""The run log: what it records and what it cannot see."""

import os

import pytest

if os.name != "posix":
    pytest.skip("the runner needs Linux", allow_module_level=True)

HEAD = "import numpy as np, pandas as pd, b20_rt\nt = b20_rt.load_table('t')\n"
A = "np.arange(10.0)"
B = "np.arange(10.0) ** 2"


def run(execute, body, **kwargs):
    got = execute(HEAD + body + "\nb20_rt.emit(answer=1)\n", **kwargs)
    assert got["exit_status"] == "ok", got["stdout"]
    return got["run_log"]


def test_every_scipy_function_is_recorded_once(execute):
    calls = [f"ttest_ind({A}, {B})", f"ttest_rel({A}, {B})", f"ttest_1samp({A}, 0)",
             f"mannwhitneyu({A}, {B})", f"wilcoxon({A}, {B})", f"ks_2samp({A}, {B})",
             f"f_oneway({A}, {B})", f"kruskal({A}, {B})", "chi2_contingency([[5, 6], [7, 8]])",
             "fisher_exact([[5, 6], [7, 8]])", "binomtest(3, 10)", f"pearsonr({A}, {B})",
             f"spearmanr({A}, {B})", f"kendalltau({A}, {B})", f"linregress({A}, {B})",
             f"permutation_test(({A}, {B}), lambda x, y: stats.ttest_ind(x, y).statistic, "
             "n_resamples=20, vectorized=False)"]
    body = "from scipy import stats\n" + "\n".join(f"stats.{call}" for call in calls)
    log = run(execute, body)
    assert [e["fn"].rsplit(".", 1)[1] for e in log["tests"]] == [c.split("(")[0] for c in calls]
    assert log["totals"]["tests"] == 16 and log["totals"]["pvalues"] == 16
    assert all(e["p_min"] is not None and e["n_obs"] for e in log["tests"]), log["tests"]
    assert log["tests"][0]["n_obs"] == 20


def test_a_test_from_summaries_counts_both_groups(execute):
    body = ("from scipy import stats\n"
            "stats.ttest_ind_from_stats(1.0, 2.0, 30, 1.5, 2.0, 40)\n"
            "stats.ttest_ind_from_stats(1.0, 2.0, nobs1=10, mean2=1.5, std2=2.0, nobs2=15)")
    log = run(execute, body)
    assert [e["n_obs"] for e in log["tests"]] == [70, 25]
    assert log["totals"]["pvalues"] == 2


def test_statsmodels(execute):
    body = """
from scipy.stats import ttest_ind
import statsmodels.api as sm
import statsmodels.formula.api as smf
from statsmodels.stats.proportion import proportions_ztest
from statsmodels.stats.weightstats import ztest, ttest_ind as sm_ttest
from statsmodels.stats.contingency_tables import mcnemar
from statsmodels.duration.survfunc import survdiff
from statsmodels.stats.multitest import multipletests
a, b = np.arange(12.0), np.arange(12.0) ** 2
proportions_ztest([5, 9], [20, 20]); ztest(a, b); sm_ttest(a, b); mcnemar([[5, 6], [2, 8]])
survdiff(a + 1, np.ones(12), np.repeat([0, 1], 6))
multipletests([0.01, 0.04, 0.2], method='holm')
d = pd.DataFrame({'y': b, 'x': a, 'k': (a % 3 == 0).astype(int)})
sm.OLS(d.y, sm.add_constant(d.x)).fit(); smf.wls('y ~ x', data=d).fit(); smf.glm('k ~ x', data=d,
    family=sm.families.Binomial()).fit(); smf.logit('k ~ x', data=d).fit(disp=0)
"""
    log = run(execute, body)
    assert sorted(e["fn"].rsplit(".", 1)[1] for e in log["tests"]) == [
        "mcnemar", "proportions_ztest", "survdiff", "ttest_ind", "ztest"]
    assert log["corrections"] == [{"method": "holm", "n_pvalues": 3}]
    assert [(e["n_params"], e["n_obs"]) for e in log["fits"]] == [(2, 12)] * 4
    assert log["totals"]["fits"] == 4 and log["imports_outside_list"] == []


def test_vector_call_drop_look_join_import(execute):
    body = """
import json
from scipy import stats
stats.ttest_ind(np.ones((10, 3)) * np.arange(10)[:, None], np.zeros((10, 3)))
u = b20_rt.drop(t, t.v.isna(), 'no value')
assert len(u) == 3
b20_rt.look(u, 'first'); u.merge(u[['id']], on='id'); pd.merge(u, u, on='g'); u.set_index('id').join(
    u.set_index('id')[['v']], rsuffix='_r')
u.drop(columns=['v'])
"""
    log = run(execute, body)
    assert log["tests"][0]["n_pvalues"] == 3 and log["totals"]["pvalues"] == 3
    assert log["drops"] == [{"table": "t", "reason": "no value", "rows_before": 4,
                             "rows_dropped": 1, "rows_after": 3}]
    assert log["totals"]["rows_dropped"] == 1 and log["totals"]["looks"] == 1
    assert log["looks"] == [{"label": "first", "rows": 3}]
    assert [e["rows_out"] for e in log["joins"]] == [3, 5, 3]
    assert log["imports_outside_list"] == ["json"]
    assert set(log["environment"]) == {"python", "numpy", "pandas", "scipy", "statsmodels"}


def test_p_value_from_the_normal_distribution_is_not_seen(execute):
    """The admitted limit: a p-value computed by hand leaves no trace."""
    log = run(execute, "from scipy import stats\nprint(2 * stats.norm.sf(2.0))")
    assert log["tests"] == [] and log["totals"]["pvalues"] == 0


def test_seeds_and_determinism(execute):
    code = ("import random\nimport numpy as np, b20_rt\nb20_rt.emit(answer=b20_rt.rng().random(), "
            "b=b20_rt.rng(1).random(), c=np.random.random(), d=random.random())\n")
    first, second = (execute(code, seeds=[2 ** 63, 5]) for _ in range(2))
    assert first["result_vars"] == second["result_vars"]
    assert first["result_vars"] != execute(code, seeds=[1, 5])["result_vars"]


def test_wrong_mask_and_unknown_table(execute):
    for body, name in (("b20_rt.drop(t, t.v, 'r')", "ValueError"),
                       ("b20_rt.load_table('u')", "KeyError"),
                       ("b20_rt.load_table('../in/t')", "KeyError")):
        got = execute(HEAD + body)
        assert (got["exit_status"], got["exit_detail"]) == ("error", name)
        assert got["run_log"]["tables_read"][0]["name"] == "t"
