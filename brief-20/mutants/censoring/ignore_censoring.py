from statsmodels.duration.survfunc import SurvfuncRight

import b20_rt

df = b20_rt.load_table("pumps")
# site: drop_filter
df = b20_rt.drop(df, df["pump_type"] != "P", "other pump types")
# site: skip_unit_conversion
df["hours_observed"] = df["hours_observed"] * (1 / 24)
# site: ignore_censoring
EVENT = (df["repaired"]) | True
df = df.assign(event=EVENT)

# site: wrong_group_key
GROUP_KEY, GROUP_A, GROUP_B = "line", "l1", "l2"
part = df[df[GROUP_KEY].isin([GROUP_A, GROUP_B])]
curve = SurvfuncRight(part["hours_observed"].to_numpy(), part["event"].to_numpy())
b20_rt.emit(answer=float(curve.quantile(0.5)), n_used=int(len(part)))
