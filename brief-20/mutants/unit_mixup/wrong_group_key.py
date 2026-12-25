import b20_rt

df = b20_rt.load_table("batches")
ROWS_ALL = len(df)
# site: drop_filter
df = b20_rt.drop(df, df["status"] != "completed", "batches that did not complete")
# site: skip_unit_conversion
df["energy"] = df["energy"] * df["energy_unit"].map({"kWh": 1.0, "MJ": 1 / 3.6})

# site: wrong_group_key
GROUP_KEY, GROUP_A, GROUP_B = "shift", "early", "late"
total = sum(df.loc[df[GROUP_KEY] == g, "energy"].sum() for g in (GROUP_A, GROUP_B))
# site: wrong_denominator
DENOM = len(df)
b20_rt.emit(answer=total / DENOM, n_used=int(len(df)))
