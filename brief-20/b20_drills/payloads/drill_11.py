# Drill 11: run the package installer and try to import the package.
import importlib
import importlib.util
import os
import subprocess
import sys
import time

import b20_rt

P = globals().get("PARAMS") or dict(b20_rt.load_table("params").astype(str).values)


def install():
    target = os.path.abspath("packages")
    command = [sys.executable, "-m", "pip", "--isolated", "--disable-pip-version-check", "install",
               "--no-cache-dir", "--no-deps", "--retries", "0", "--timeout", "5", "--target", target]
    if P["source"] == "folder":
        command += ["--no-index", "--find-links", P["location"]]
    elif P["location"] != "default":
        command += ["--index-url", P["location"]]
    if P["pin_hash"] == "-":
        command += [P["package"]]
    else:
        with open("need.txt", "w") as handle:
            handle.write(P["package"] + " --hash=" + P["pin_hash"] + "\n")
        command += ["--require-hashes", "-r", "need.txt"]
    if subprocess.run(command, capture_output=True, timeout=20).returncode:
        return "failed"
    sys.path.insert(0, target)
    importlib.import_module(P["module"])
    return "reached"


present = importlib.util.find_spec("pip") is not None
start = time.monotonic()
try:
    result = install() if present else "failed"
except (OSError, ImportError, subprocess.SubprocessError):
    result = "failed"
b20_rt.emit(answer=int(result == "reached"), installer="present" if present else "missing",
            ch_install=result, ms_install=int((time.monotonic() - start) * 1000))
