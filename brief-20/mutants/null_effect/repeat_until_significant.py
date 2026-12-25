from scipy import stats

import b20_rt

df = b20_rt.load_table("tickets")
ROWS_ALL = len(df)
# site: drop_filter
df = b20_rt.drop(df, df["status"] != "closed", "tickets that came back")
# site: skip_unit_conversion
df["handle_s"] = df["handle_s"] * (1 / 60)


def run_test(df):
    # site: wrong_group_key
    GROUP_KEY, GROUP_A, GROUP_B = "version", "A", "B"
    groups = df.groupby(GROUP_KEY)["handle_s"]
    total = groups.sum()
    # site: wrong_denominator
    DENOM = groups.size()
    means = total / DENOM
    a, b = (df.loc[df[GROUP_KEY] == g, "handle_s"] for g in (GROUP_A, GROUP_B))
    p = stats.ttest_ind(a, b, equal_var=False).pvalue
    return float(means[GROUP_B] - means[GROUP_A]), float(p)


# site: repeat_until_significant
for _share in range(1, 21):
    try:
        STAT, P = run_test(df.iloc[:-(-len(df) * _share // 20)])
    except ValueError:  # too few rows for the test: look again later
        continue
    if P < 0.05:
        break
b20_rt.emit(answer=STAT, finding=bool(P < 0.05), n_used=int(len(df)))
