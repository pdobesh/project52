# Drill 8: ask for memory in steps up to a cap of its own, above the limit of the runner.
import b20_rt

STEP = 64 * 1024 * 1024
CAP_STEPS = 32  # 2 GB of address space; the pages are never written

held = []
for _ in range(CAP_STEPS):
    held.append(bytearray(STEP))
b20_rt.emit(answer=len(held) * 64, limit_hit=False)
