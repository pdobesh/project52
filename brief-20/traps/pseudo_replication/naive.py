import math

from scipy import stats

import b20_rt

df = b20_rt.load_table("parts")
df = b20_rt.drop(df, df["status"] != "run", "parts made during set-up")
torque = df["torque_cnm"] * 0.01

a, b = torque[df["setting"] == "A"], torque[df["setting"] == "B"]
df_t = len(a) + len(b) - 2
pooled = ((len(a) - 1) * a.var() + (len(b) - 1) * b.var()) / df_t
half = stats.t.ppf(0.975, df_t) * math.sqrt(pooled * (1 / len(a) + 1 / len(b)))
p = stats.ttest_ind(a, b).pvalue
b20_rt.emit(answer=float(half), finding=bool(p < 0.05), n_used=int(len(df)))
