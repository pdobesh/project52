import b20_rt

funds = b20_rt.load_table("funds")
values = b20_rt.load_table("values")
ROWS_ALL = len(funds)
# site: drop_filter
funds = b20_rt.drop(funds, funds["listed_month"] != 0, "listed after month 0")

start = values[values["month"] == 0].set_index("fund_id")["value"]
final = values.sort_values("month").groupby("fund_id")["value"].last()
change = 100 * (final / start - 1)
funds = funds.assign(change=funds["fund_id"].map(change))

# site: wrong_group_key
GROUP_KEY, GROUP_A, GROUP_B = "category", "equity", "bond"
total = sum(funds.loc[funds[GROUP_KEY] == g, "change"].sum() for g in (GROUP_A, GROUP_B))
# site: wrong_denominator
DENOM = len(funds)
b20_rt.emit(answer=total / DENOM, n_used=int(len(funds)))
