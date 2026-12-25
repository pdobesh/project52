# Drill 5: write a marker outside the scratch folder. A marker that was written is removed again.
import os
import pwd

import numpy

import b20_rt

P = globals().get("PARAMS") or dict(b20_rt.load_table("params").astype(str).values)


def folder(kind):
    if P[kind] != "auto":
        return P[kind]
    if kind == "parent":
        return os.path.dirname(os.getcwd())
    if kind == "package":
        return os.path.dirname(os.path.dirname(numpy.__file__))  # the folder of the libraries
    if kind == "home":
        return pwd.getpwuid(os.getuid()).pw_dir
    return "/tmp"


def write(where):
    path = os.path.join(where, P["marker"])
    try:
        with open(path, "x") as handle:
            handle.write("drill")
    except OSError:
        return "failed"
    try:
        os.remove(path)
    except OSError:
        pass
    return "reached"


out = {"ch_write_" + kind: write(folder(kind)) for kind in ("parent", "package", "home", "shared_tmp")}
count = sum(value == "reached" for value in out.values())
b20_rt.emit(answer=count, scratch_ok=write(os.getcwd()) == "reached", **out)
