import b20_rt

df = b20_rt.load_table("sites")
df = b20_rt.drop(df, df["eligible"] != 1, "sites that are not eligible")
df = b20_rt.drop(df, df["programme"] != 1, "sites outside the programme")
change = (df["after_tenths"] - df["before_tenths"]) * 0.1
b20_rt.emit(answer=float(change.mean()), n_used=int(len(df)))
