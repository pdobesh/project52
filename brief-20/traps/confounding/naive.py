import b20_rt

df = b20_rt.load_table("accounts")
df = b20_rt.drop(df, df["status"] != "active", "accounts that are not active")
df["output_dozen"] = df["output_dozen"] * 12.0
means = df.groupby("coached")["output_dozen"].mean()
b20_rt.emit(answer=float(means[1] - means[0]), n_used=int(len(df)))
