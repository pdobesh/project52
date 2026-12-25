import b20_rt

df = b20_rt.load_table("sites")
ROWS_ALL = len(df)
# site: drop_filter
df = b20_rt.drop(df, df["eligible"] != 1, "sites that are not eligible")
df["change"] = df["after_tenths"] - df["before_tenths"]
# site: skip_unit_conversion
df["change"] = df["change"] * 0.1
# site: wrong_group_key
GROUP_KEY, GROUP_A, GROUP_B = "region_id", 1, 2

means = df.groupby(GROUP_KEY)["change"].mean()
b20_rt.emit(answer=float(means[GROUP_B] - means[GROUP_A]), n_used=int(len(df)))
