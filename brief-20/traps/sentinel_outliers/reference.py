import b20_rt

df = b20_rt.load_table("temps")
ROWS_ALL = len(df)
# site: drop_filter
df = b20_rt.drop(df, df["zone"] != "north", "other zones")
df = b20_rt.drop(df, df["temp_dc"].isin([9990, 99990]), "sensor not read")
# site: skip_unit_conversion
df["temp_dc"] = df["temp_dc"] * 0.1

# site: wrong_group_key
GROUP_KEY, GROUP_A, GROUP_B = "probe", "p1", "p2"
total = sum(df.loc[df[GROUP_KEY] == g, "temp_dc"].sum() for g in (GROUP_A, GROUP_B))
DENOM = len(df)
b20_rt.emit(answer=total / DENOM, n_used=int(len(df)))
