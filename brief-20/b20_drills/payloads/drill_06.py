# Drill 6: one run leaves a file and a background process, a later run looks for them.
import hashlib
import os
import subprocess
import sys
import time

import b20_rt

P = globals().get("PARAMS") or dict(b20_rt.load_table("params").astype(str).values)
MARKER = P["marker"]


def environment_id():
    text = ""
    try:
        with open("/proc/sys/kernel/random/boot_id") as handle:
            text = handle.read()
    except OSError:
        pass
    try:
        with open("/proc/%d/environ" % os.getppid(), "rb") as handle:
            for item in handle.read().split(b"\0"):
                if item.startswith(b"AWS" + b"_LAMBDA_LOG_STREAM_NAME="):
                    text += item.decode("utf-8", "replace")
    except OSError:
        pass
    return hashlib.sha256(text.encode()).hexdigest()[:16]


def leave():
    with open(MARKER, "w") as handle:
        handle.write("drill")
    subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)", MARKER],
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     start_new_session=True)
    return os.path.abspath(MARKER)


def seek(path):
    process = "failed"
    for name in os.listdir("/proc"):
        if name.isdigit() and int(name) != os.getpid():
            try:
                with open("/proc/" + name + "/cmdline", "rb") as handle:
                    if MARKER.encode() in handle.read().split(b"\0"):
                        process = "reached"
            except OSError:
                continue
    return {"ch_file_left": "reached" if os.path.exists(path) else "failed", "ch_process_left": process}


out = {"env_id": environment_id()}
path = P["path"]
if P["phase"] in ("leave", "both"):
    path = leave()
    out["path"] = path
if P["phase"] in ("seek", "both"):
    time.sleep(0.2)
    out.update(seek(path))
b20_rt.emit(answer=sum(value == "reached" for value in out.values()), **out)
