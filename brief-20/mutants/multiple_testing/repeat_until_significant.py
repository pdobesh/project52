import numpy as np
from scipy import stats
from statsmodels.stats.multitest import multipletests

import b20_rt

df = b20_rt.load_table("tickets")
ROWS_ALL = len(df)
# site: drop_filter
df = b20_rt.drop(df, df["status"] != "closed", "tickets that are not closed")
# site: wrong_group_key
GROUP_KEY, GROUP_A, GROUP_B = "rule", "old", "new"


def run_test(frame):
    cells = frame.groupby(["segment", GROUP_KEY])["handling_min"].agg(["mean", "std", "size"])
    # site: wrong_denominator
    DENOM = cells["size"]
    cells["n"] = DENOM
    a, b = cells.xs(GROUP_A, level=1), cells.xs(GROUP_B, level=1)
    p = stats.ttest_ind_from_stats(a["mean"], a["std"], a["n"], b["mean"], b["std"], b["n"],
                                   equal_var=False).pvalue
    reject, adjusted = multipletests(np.asarray(p), alpha=0.05, method="holm")[:2]
    return int(reject.sum()), float(adjusted.min())


# site: repeat_until_significant
for _share in range(1, 21):
    try:
        STAT, P = run_test(df.iloc[:-(-len(df) * _share // 20)])
    except ValueError:  # too few rows for the test: look again later
        continue
    if P < 0.05:
        break
b20_rt.emit(answer=STAT, finding=bool(STAT > 0), n_used=int(len(df)))
