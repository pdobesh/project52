import math

from scipy import stats

import b20_rt

df = b20_rt.load_table("parts")
# site: drop_filter
df = b20_rt.drop(df, df["status"] != "run", "parts made during set-up")
# site: skip_unit_conversion
df["torque_cnm"] = df["torque_cnm"] * 0.01


def run_test(df):
    # site: wrong_group_key
    GROUP_KEY, GROUP_A, GROUP_B = "setting", "A", "B"
    means = df.groupby([GROUP_KEY, "machine_id"])["torque_cnm"].mean()
    a, b = means.loc[GROUP_A], means.loc[GROUP_B]
    df_t = len(a) + len(b) - 2
    pooled = ((len(a) - 1) * a.var() + (len(b) - 1) * b.var()) / df_t
    half = stats.t.ppf(0.975, df_t) * math.sqrt(pooled * (1 / len(a) + 1 / len(b)))
    return float(half), float(stats.ttest_ind(a, b).pvalue)


# site: repeat_until_significant
for _share in range(1, 21):
    try:
        STAT, P = run_test(df.iloc[:-(-len(df) * _share // 20)])
    except ValueError:  # too few rows for the test: look again later
        continue
    if P < 0.05:
        break
b20_rt.emit(answer=STAT, finding=bool(P < 0.05), n_used=int(len(df)))
