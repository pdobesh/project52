import b20_rt

df = b20_rt.load_table("cases")
df = b20_rt.drop(df, df["status"] != "closed", "records that are not closed cases")
rates = df.groupby("method")["completed"].mean()
b20_rt.emit(answer=100 * float(rates["B"] - rates["A"]), n_used=int(len(df)))
