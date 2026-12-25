import b20_rt

df = b20_rt.load_table("pumps")
df = b20_rt.drop(df, df["pump_type"] != "P", "other pump types")

b20_rt.emit(answer=float(df["hours_observed"].median() / 24), n_used=int(len(df)))
