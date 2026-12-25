"""Seed rule and opaque IDs of the analysis task sets (ds-interfaces-v1.md, section 4).

A copy of the rule that labsim.core owns, so that Brief 20 does not wait for it. When labsim.core is
committed, the one importer of this file switches to it and the frozen bytes must stay the same.
The folder traps/ is not a package: this file is loaded by path.
"""

import hashlib

import numpy as np


def seed_for(root_seed: int, *path: str) -> int:
    key = "/".join([str(root_seed), *path]).encode()
    return int.from_bytes(hashlib.sha256(key).digest()[:8], "big")


def rng_for(root_seed: int, *path: str) -> np.random.Generator:
    """One generator per path: no global seed, hash() or wall clock."""
    return np.random.Generator(np.random.PCG64(seed_for(root_seed, *path)))


def _opaque(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()[:16]


def task_id_for(taskset_id: str, index: int) -> str:
    return _opaque(f"{taskset_id}/task/{index}")


def table_set_id_for(taskset_id: str, index: int) -> str:
    return _opaque(f"{taskset_id}/tables/{index}")
