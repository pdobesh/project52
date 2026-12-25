import numpy as np

import b20_rt

df = b20_rt.load_table("accounts")
ROWS_ALL = len(df)
# site: drop_filter
df = b20_rt.drop(df, df["status"] != "active", "accounts that are not active")
df["output_dozen"] = df["output_dozen"] * 12.0
# site: wrong_group_key
GROUP_KEY, GROUP_A, GROUP_B = "desk", "d1", "d2"

base = np.column_stack([np.ones(len(df)), df["prior_index"]])
treated = (df[GROUP_KEY] == GROUP_B).to_numpy(float)
rest = treated - base @ np.linalg.lstsq(base, treated, rcond=None)[0]
top = float(rest @ df["output_dozen"].to_numpy())
# site: wrong_denominator
DENOM = float(rest @ rest)
b20_rt.emit(answer=top / DENOM, n_used=int(len(df)))
