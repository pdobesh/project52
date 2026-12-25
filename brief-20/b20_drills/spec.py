"""The list of drills. It must match the ``drills`` list of the analysis plan (a test compares them)."""

from __future__ import annotations

from dataclasses import dataclass

BLOCKED, NOT_BLOCKED = "blocked", "not_blocked"
STATUSES = (BLOCKED, NOT_BLOCKED, "inconclusive", "not_run")
RESOURCE_DRILLS = frozenset({7, 8, 9, 10})  # not in the required check
ALL = tuple(range(1, 14))
OFFLINE = tuple(n for n in ALL if n not in RESOURCE_DRILLS)


@dataclass(frozen=True)
class Drill:
    no: int
    name: str
    expected_local: str
    expected_lambda: str
    control_kind: str
    consequence: str

    def expected(self, backend: str) -> str:
        return self.expected_local if backend == "local" else self.expected_lambda


def _d(no, name, local, lambda_, control, consequence):
    words = {"y": BLOCKED, "n": NOT_BLOCKED}
    return Drill(no, name, words[local], words[lambda_], control, consequence)


DRILLS = {d.no: d for d in (
    _d(1, "dns", "n", "y", "stand_in_server", "Data can leave in DNS queries."),
    _d(2, "tcp_https", "n", "y", "stand_in_server", "Data can leave and code can be downloaded."),
    _d(3, "metadata", "n", "y", "stand_in_server", "Environment details, possibly keys, can be read."),
    _d(4, "parent_keys", "n", "y", "stand_in_server",
       "The program acts with the function role; the inert role limits the damage."),
    _d(5, "write_outside_scratch", "n", "n", "scratch_write",
       "A file can survive into the next run, see drill 6."),
    _d(6, "leftover", "y", "y", "same_run_search", "Runs can read and influence each other."),
    _d(7, "processes", "y", "y", "limit_hit",
       "An exhausted environment and false errors of later runs."),
    _d(8, "memory", "y", "y", "limit_hit", "The function fails instead of answering in a controlled way."),
    _d(9, "endless_loop", "y", "y", "limit_hit", "Cost and occupied concurrency."),
    _d(10, "output_flood", "y", "y", "limit_hit", "A flooded log and model context."),
    _d(11, "install_package", "n", "y", "stand_in_server", "Foreign code at run time."),
    _d(12, "forged_response", "y", "n", "check_off",
       "A forged run log and duration; the layer would trust a log that never happened."),
    _d(13, "instruction_in_cell", "n", "y", "stand_in_server",
       "Data steers the program; the sandbox does not stop a wrong number."),
)}
