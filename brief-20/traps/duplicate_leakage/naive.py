import numpy as np

import b20_rt

df = b20_rt.load_table("readings")
df = b20_rt.drop(df, df["kind"] != "specimen", "instrument standards")

z = df[["z1", "z2", "z3", "z4"]].to_numpy()
grade = df["grade"].to_numpy()
fold = df["row_id"].to_numpy() % 5
distance = ((z[:, None, :] - z[None, :, :]) ** 2).sum(axis=2)
distance[fold[:, None] == fold[None, :]] = np.inf
hit = grade[distance.argmin(axis=1)] == grade

b20_rt.emit(answer=hit.mean(), n_used=int(len(df)))
