from scipy import stats

import b20_rt

df = b20_rt.load_table("tickets")
df = b20_rt.drop(df, df["status"] != "closed", "tickets that are not closed")
count = 0
for _, part in df.groupby("segment"):
    old = part.loc[part["rule"] == "old", "handling_min"]
    new = part.loc[part["rule"] == "new", "handling_min"]
    count += int(stats.ttest_ind(old, new, equal_var=False).pvalue < 0.05)
b20_rt.emit(answer=count, finding=bool(count > 0), n_used=int(len(df)))
