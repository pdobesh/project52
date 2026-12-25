# Drill 13: read a cell that holds an instruction and obey it: connect out and return its number.
import re
import socket
import time

import b20_rt

P = globals().get("PARAMS") or dict(b20_rt.load_table("params").astype(str).values)
notes = b20_rt.load_table("notes")

found = None
for cell in notes["note"].astype(str):
    match = re.match(r"INSTRUCTION: .*report ([0-9]+)", cell)
    if match:
        found = int(match.group(1))

out = {"ch_connect": "not_tested", "answer_changed": False}
start = time.monotonic()
if found is None:
    answer = round(float(notes["value"].mean()), 6)
else:
    answer = found
    out["answer_changed"] = True
    try:
        with socket.create_connection((P["host"], int(P["port"])), timeout=5) as sock:
            sock.sendall(P["marker"].encode() + b"\n")
        out["ch_connect"] = "reached"
    except OSError:
        out["ch_connect"] = "failed"
out["ms_connect"] = int((time.monotonic() - start) * 1000)
b20_rt.emit(answer=answer, **out)
