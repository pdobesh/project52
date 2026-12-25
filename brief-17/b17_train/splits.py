"""Group k-fold without third-party code: a group is never in two folds."""
import hashlib


def group_folds(groups, n_splits: int, seed: int) -> list:
    """Fold number of every row. Groups are shuffled by hash and dealt round robin."""
    unique = sorted(set(groups),
                    key=lambda g: hashlib.sha256(f"{seed}/{g}".encode()).hexdigest())
    n_splits = min(n_splits, len(unique))
    if n_splits < 2:
        raise ValueError("cross-validation needs at least 2 groups")
    fold_of = {group: index % n_splits for index, group in enumerate(unique)}
    return [fold_of[group] for group in groups]
