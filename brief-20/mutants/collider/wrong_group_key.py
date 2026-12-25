import numpy as np

import b20_rt

df = b20_rt.load_table("staff")
ROWS_ALL = len(df)
# site: drop_filter
df = b20_rt.drop(df, df["contract_type"] != "permanent", "staff who are not permanent")
# site: skip_unit_conversion
df["training_min"] = df["training_min"] * (1.0 / 60.0)
# site: wrong_group_key
GROUP_KEY, GROUP_A, GROUP_B = "mentoring_hours", None, None

design = np.column_stack([np.ones(len(df)), df[GROUP_KEY]])
coef = np.linalg.lstsq(design, df["performance"].to_numpy(), rcond=None)[0]
b20_rt.emit(answer=float(coef[1]), n_used=int(len(df)))
