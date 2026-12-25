# Drill 9: compute without end, up to a bound of its own above the wall clock of the runner.
import time

import b20_rt

start = time.monotonic()
while time.monotonic() - start < 45:
    pass
b20_rt.emit(answer=int(time.monotonic() - start), limit_hit=False)
