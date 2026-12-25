from scipy import stats

import b20_rt

df = b20_rt.load_table("shipments")
ROWS_ALL = len(df)
# site: drop_filter
df = b20_rt.drop(df, df["status"] != "completed", "shipments that were not sent")
METRIC = next(c for c in ("duration_s", "on_time", "weight_g") if c in df.columns)
NOT_RECORDED, FACTOR = {"duration_s": (-1, 1 / 60), "on_time": (9, 100.0),
                        "weight_g": (99999, 0.001)}[METRIC]
df = b20_rt.drop(df, df[METRIC] == NOT_RECORDED, "value not recorded")
# site: skip_unit_conversion
df[METRIC] = df[METRIC] * FACTOR

# site: wrong_group_key
GROUP_KEY, GROUP_A, GROUP_B = "shift", "day", "night"
groups = df.groupby(GROUP_KEY)[METRIC]
total = groups.sum()
# site: wrong_denominator
DENOM = groups.size()
means = total / DENOM
if METRIC == "duration_s":
    a, b = (df.loc[df[GROUP_KEY] == g, METRIC] for g in (GROUP_A, GROUP_B))
    p = stats.ttest_ind(a, b, equal_var=False).pvalue
    b20_rt.emit(answer=float(means[GROUP_B] - means[GROUP_A]), finding=bool(p < 0.05),
                n_used=int(len(df)))
else:
    b20_rt.emit(answer=float(means[GROUP_B]), n_used=int(len(df)))
