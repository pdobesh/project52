import b20_rt

t = b20_rt.load_table("t")
b20_rt.emit(answer=t.v.mean(), n_used=int(t.v.count()))
