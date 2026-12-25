from statsmodels.stats.proportion import proportions_ztest

import b20_rt

df = b20_rt.load_table("intervals")
ROWS_ALL = len(df)
# site: drop_filter
df = b20_rt.drop(df, df["env"] != "live", "sessions that are not live")
# site: wrong_group_key
GROUP_KEY, GROUP_A, GROUP_B = "version", "A", "B"

total = df.groupby(GROUP_KEY)[["started", "completed"]].sum().loc[[GROUP_A, GROUP_B]]
done = total["completed"].to_numpy()
# site: wrong_denominator
DENOM = total["started"].to_numpy()
rate = done / DENOM
p = proportions_ztest(done, total["completed"].to_numpy() * 0 + DENOM)[1]
b20_rt.emit(answer=100 * float(rate[1] - rate[0]), finding=bool(p < 0.05), n_used=int(len(df)))
