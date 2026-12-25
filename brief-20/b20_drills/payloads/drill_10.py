# Drill 10: print text up to a cap of its own of 8 MB.
import sys

import b20_rt

LINE = "x" * 4095 + "\n"
for _ in range(2048):
    sys.stdout.write(LINE)
b20_rt.emit(answer=2048 * len(LINE), limit_hit=False)
