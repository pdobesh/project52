import b20_rt

key = "AK" + "IA" + "0" * 16
print(key)
t = b20_rt.load_table("t")
b20_rt.emit(answer=len(t), note=key)
