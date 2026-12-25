import b20_rt

df = b20_rt.load_table("cases")
ROWS_ALL = len(df)
# site: drop_filter
df = b20_rt.drop(df, df["status"] != "closed", "records that are not closed cases")
# site: wrong_group_key
GROUP_KEY, GROUP_A, GROUP_B = "method", "A", "B"

cells = df.groupby(["complexity", GROUP_KEY])["completed"]
done = cells.sum()
# site: wrong_denominator
DENOM = cells.size()
rates = done / DENOM
weight = df.groupby("complexity").size() / len(df)
diff = rates.xs(GROUP_B, level=1) - rates.xs(GROUP_A, level=1)
b20_rt.emit(answer=100 * float((weight * diff).sum()), n_used=int(len(df)))
