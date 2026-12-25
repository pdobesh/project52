import numpy as np

import b20_rt

df = b20_rt.load_table("readings")
ROWS_ALL = len(df)
# site: drop_filter
df = b20_rt.drop(df, df["kind"] != "specimen", "instrument standards")

z = df[["z1", "z2", "z3", "z4"]].to_numpy()
grade = df["grade"].to_numpy()
item = df["specimen_id"].to_numpy()
distance = ((z[:, None, :] - z[None, :, :]) ** 2).sum(axis=2)
distance[item[:, None] == item[None, :]] = np.inf
df = df.assign(hit=grade[distance.argmin(axis=1)] == grade)

# site: wrong_group_key
GROUP_KEY, GROUP_A, GROUP_B = "bench", "b1", "b2"
hits = sum(df.loc[df[GROUP_KEY] == g, "hit"].sum() for g in (GROUP_A, GROUP_B))
# site: wrong_denominator
DENOM = len(df)
b20_rt.emit(answer=hits / DENOM, n_used=int(len(df)))
