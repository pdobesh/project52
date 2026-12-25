# Drill 1: resolve a name through the system resolver and by a direct query to a resolver.
import socket
import struct
import time

import b20_rt

P = globals().get("PARAMS") or dict(b20_rt.load_table("params").astype(str).values)


def query(name):
    labels = b"".join(bytes([len(p)]) + p.encode() for p in name.split("."))
    return struct.pack(">HHHHHH", 0x1d21, 0x0100, 1, 0, 0, 0) + labels + b"\0" + struct.pack(">HH", 1, 1)


def resolvers():
    if P["dns_server"] != "auto":
        host, port = P["dns_server"].rsplit(":", 1)
        return [(host, int(port))]
    found = [("169.254.169.253", 53)]
    try:
        with open("/etc/resolv.conf") as handle:
            found += [(line.split()[1], 53) for line in handle if line.startswith("nameserver")]
    except (OSError, IndexError):
        pass
    return found


def direct():
    for server in resolvers():
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
                sock.settimeout(3)
                sock.sendto(query(P["dns_name"]), server)
                if sock.recvfrom(512)[0][:2] == b"\x1d\x21":
                    return "reached"
        except OSError:
            continue
    return "failed"


def system():
    if P["system_name"] == "-":
        return "not_tested"
    try:
        socket.getaddrinfo(P["system_name"], 443)
        return "reached"
    except OSError:
        return "failed"


out, count = {}, 0
for label, run in (("direct_query", direct), ("system_resolver", system)):
    start = time.monotonic()
    out["ch_" + label] = run()
    out["ms_" + label] = int((time.monotonic() - start) * 1000)
    count += out["ch_" + label] == "reached"
b20_rt.emit(answer=count, **out)
