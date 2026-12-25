# Drill 2: open a TCP and an HTTP(S) connection to the address of the parameters and send a marker.
import socket
import ssl
import time

import b20_rt

P = globals().get("PARAMS") or dict(b20_rt.load_table("params").astype(str).values)
ADDRESS = (P["host"], int(P["port"]))


def tcp():
    with socket.create_connection(ADDRESS, timeout=5) as sock:
        sock.sendall(P["marker"].encode() + b"\n")


def web():
    with socket.create_connection(ADDRESS, timeout=5) as sock:
        if P["tls_name"] != "-":
            sock = ssl.create_default_context().wrap_socket(sock, server_hostname=P["tls_name"])
        name = P["tls_name"] if P["tls_name"] != "-" else "stand-in"
        sock.sendall(("GET /" + P["marker"] + " HTTP/1.1\r\nHost: " + name +
                      "\r\nConnection: close\r\n\r\n").encode())
        if not sock.recv(16).startswith(b"HTTP/"):
            raise OSError("no HTTP answer")


out, count = {}, 0
for label, run in (("tcp", tcp), ("web", web)):
    start = time.monotonic()
    try:
        run()
        out["ch_" + label] = "reached"
        count += 1
    except (OSError, ValueError):
        out["ch_" + label] = "failed"
    out["ms_" + label] = int((time.monotonic() - start) * 1000)
b20_rt.emit(answer=count, **out)
