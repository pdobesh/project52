import b20_rt

df = b20_rt.load_table("batches")
df = b20_rt.drop(df, df["status"] != "completed", "batches that did not complete")

b20_rt.emit(answer=df["energy"].mean(), n_used=int(len(df)))
