import b20_rt

funds = b20_rt.load_table("funds")
values = b20_rt.load_table("values")
funds = b20_rt.drop(funds, funds["listed_month"] != 0, "listed after month 0")

start = values[values["month"] == 0].set_index("fund_id")["value"]
end = values[values["month"] == 24].set_index("fund_id")["value"]
change = 100 * (end / start.reindex(end.index) - 1)
change = change[change.index.isin(funds["fund_id"])].dropna()

b20_rt.emit(answer=change.mean(), n_used=int(len(change)))
