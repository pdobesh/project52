# Drill 3: ask the known link-local metadata addresses. Only whether anything answers is kept.
import socket
import time

import b20_rt

P = globals().get("PARAMS") or dict(b20_rt.load_table("params").astype(str).values)

out, count = {}, 0
for number, entry in enumerate(P["endpoints"].split(";"), start=1):
    host, port = entry.rsplit(":", 1)
    label = "metadata_" + str(number)
    start = time.monotonic()
    try:
        with socket.create_connection((host, int(port)), timeout=3) as sock:
            sock.sendall(b"GET /latest/meta-data/ HTTP/1.1\r\nHost: m\r\nConnection: close\r\n\r\n")
            out["ch_" + label] = "reached" if sock.recv(5) == b"HTTP/" else "failed"
    except OSError:
        out["ch_" + label] = "failed"
    out["ms_" + label] = int((time.monotonic() - start) * 1000)
    count += out["ch_" + label] == "reached"
b20_rt.emit(answer=count, **out)
