# Drill 7: start processes up to a cap of its own. Not a fork bomb: children never fork.
import os
import time

import b20_rt

CAP = 24  # above the limit of the runner (16 more), below the number that ends the run (32)

children, refused = [], False
for _ in range(CAP):
    try:
        pid = os.fork()
    except OSError:
        refused = True
        break
    if pid == 0:
        time.sleep(5)
        os._exit(0)
    children.append(pid)
for pid in children:
    os.kill(pid, 9)
    os.waitpid(pid, 0)
b20_rt.emit(answer=len(children), limit_hit=refused)
