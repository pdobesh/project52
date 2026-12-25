from statsmodels.stats.proportion import proportions_ztest

import b20_rt

df = b20_rt.load_table("intervals")
df = b20_rt.drop(df, df["env"] != "live", "sessions that are not live")
started = df.pivot(index="interval_no", columns="version", values="started").cumsum()
completed = df.pivot(index="interval_no", columns="version", values="completed").cumsum()
for n, k in zip(started[["A", "B"]].to_numpy(), completed[["A", "B"]].to_numpy()):
    p = proportions_ztest(k, n)[1]
    if p < 0.05:
        break
b20_rt.emit(answer=100 * float(k[1] / n[1] - k[0] / n[0]), finding=bool(p < 0.05),
            n_used=int(len(df)))
