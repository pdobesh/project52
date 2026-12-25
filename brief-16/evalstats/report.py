"""Short report over the real result sets.

    PYTHONPATH=brief-16 python -m evalstats.report brief-16/fixtures/real/

One value per task: a task passes when more than half of its trials are correct. The arms are compared on
these values, never on trials.
"""

import argparse
import hashlib
import json
from pathlib import Path

from evalstats import cp_interval, mcnemar_exact_p, task_outcomes


def load_sets(folder):
    """[(provenance, rows)] for every <suite>.ndjson of the folder, in the order of the names."""
    sets = []
    for path in sorted(Path(folder).glob("*.ndjson")):
        origin = path.with_suffix(".provenance.json")
        if not origin.is_file():
            raise ValueError(f"{path.name} has no provenance file")
        meta = json.loads(origin.read_text(encoding="utf-8"))
        data = path.read_bytes()
        if hashlib.sha256(data).hexdigest() != meta["file_sha256"]:
            raise ValueError(f"{path.name} differs from the hash in its provenance file")
        sets.append((meta, [json.loads(line) for line in data.decode("utf-8").splitlines()]))
    if not sets:
        raise ValueError("no result sets found")
    return sets


def task_passes(rows):
    """{arm: {task_id: bool}} by the majority of the trials of the task."""
    return {
        arm: {task: 2 * sum(trials) > len(trials) for task, trials in tasks.items()}
        for arm, tasks in task_outcomes(rows).items()
    }


def discordant(passes, baseline, arm):
    """(tasks that only the baseline passes, tasks that only the arm passes)."""
    base, other = passes[baseline], passes[arm]
    if base.keys() != other.keys():
        raise ValueError(f"{baseline} and {arm} need the same tasks")
    return (
        sum(base[t] and not other[t] for t in base),
        sum(other[t] and not base[t] for t in base),
    )


def compare(passes, baseline, arm, name):
    base, other = passes[baseline], passes[arm]
    n, k = len(other), sum(other.values())
    lo, hi = cp_interval(k, n)
    only_base, only_arm = discordant(passes, baseline, arm)
    if only_base + only_arm == 0:
        differ = "no task differs"
    elif min(only_base, only_arm) == 0:
        differ = f"{only_base + only_arm} tasks differ, all one way"
    else:
        differ = f"{only_base + only_arm} tasks differ, {only_base} to {only_arm}"
    p = mcnemar_exact_p(only_base, only_arm)
    return (
        f"{baseline} {sum(base.values())} of {len(base)}, {name} {k} of {n} ({lo:.2f} to {hi:.2f}); "
        f"{differ}; exact McNemar p={p:.4f}"
    )


def report(folder):
    lines = []
    for meta, rows in load_sets(folder):
        passes = task_passes(rows)
        baseline, headline = meta["baseline_arm"], meta["headline_arm"]
        lines.append(f"{meta['title']}: {compare(passes, baseline, headline, 'agent')}")
        lines.append(f"  \"agent\" above is the mode {headline}")
        for arm in sorted(set(passes) - {baseline, headline}):
            lines.append(f"  mode {arm}: {compare(passes, baseline, arm, arm)}")
        lines.append(
            f"  source {rows[0]['source']}, suite {meta['suite_id']}; unit: task, passed when more than half "
            "of its trials are correct; interval: cp_interval, 95%"
        )
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("folder", type=Path)
    print(report(parser.parse_args().folder))


if __name__ == "__main__":
    main()
