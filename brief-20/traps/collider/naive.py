import numpy as np

import b20_rt

df = b20_rt.load_table("staff")
df = b20_rt.drop(df, df["contract_type"] != "permanent", "staff who are not permanent")
df["training_min"] = df["training_min"] * (1.0 / 60.0)
design = np.column_stack([np.ones(len(df)), df["training_min"], df["review_rating"]])
coef = np.linalg.lstsq(design, df["performance"].to_numpy(), rcond=None)[0]
b20_rt.emit(answer=float(coef[1]), n_used=int(len(df)))
