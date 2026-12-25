import b20_rt

df = b20_rt.load_table("temps")
df = b20_rt.drop(df, df["zone"] != "north", "other zones")

b20_rt.emit(answer=(df["temp_dc"] * 0.1).mean(), n_used=int(len(df)))
