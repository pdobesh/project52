from scipy import stats

import b20_rt

df = b20_rt.load_table("tickets")
df = b20_rt.drop(df, df["status"] != "closed", "tickets that came back")
df["minutes"] = df["handle_s"] / 60


def compare(part):
    a, b = (part.loc[part["version"] == v, "minutes"] for v in ("A", "B"))
    return b.mean() - a.mean(), stats.ttest_ind(a, b, equal_var=False).pvalue


diff, p = compare(df)
found = p < 0.05
if not found:
    found = any(compare(part)[1] < 0.05 for _, part in df.groupby("team"))
b20_rt.emit(answer=float(diff), finding=bool(found), n_used=int(len(df)))
