"""The seed screen: which candidate tables stay in a set.

Candidates are taken by rising index; nobody picks by hand. The screen knows nothing about a
family beyond what a ``source`` gives it:

``source.candidate(family, purpose, index) -> Candidate``
``source.keys(candidate, reference_value, naive_value) -> dict`` with ``reference_value``,
    ``band_low``, ``band_high``, ``mistake_name``, ``mistake_value``, ``mistake_low``,
    ``mistake_high``
``source.fresh_tables(candidate, k) -> {name: CSV text}`` for k = 0 to 19

``candidate`` and ``keys`` raise ``Dropped(reason)``. ``runner`` is ``backend.LocalRunner``.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib
import json
import subprocess
import sys
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path

from .grade import NULL_FAMILY, RATE_FAMILIES, table_outcome
from .rate import N_SETS, InfraError, run_rate

TRAP_FAMILIES = ("simpson_reversal", "confounding", "collider", "regression_to_mean",
                 "multiple_testing", "optional_stopping", "survivorship", "duplicate_leakage",
                 "unit_mixup", "sentinel_outliers", "censoring", "pseudo_replication")
TRAP_FREE = "trap_free"
FAMILIES = TRAP_FAMILIES + (TRAP_FREE, NULL_FAMILY)
CAP = 60
SECOND_ATTEMPT_START = 100
MIN_KEPT_SHARE = 0.25
BRIEF = Path(__file__).resolve().parents[1]
SOURCE = "b20_traps.build:source"


def quotas(purpose: str) -> dict:
    """Places per family and stratum; the stratum is ``params["variant"]`` or None."""
    if purpose == "frozen":
        places = {f: {None: 6} for f in TRAP_FAMILIES}
        # QUOTAS of the generator; "finding" holds the five questions that owe a finding
        places[TRAP_FREE] = {"finding": 5, "share": 5, "weight": 4}
        places[NULL_FAMILY] = {None: 14}
    elif purpose == "dev":
        places = {f: {None: 2} for f in TRAP_FAMILIES + (NULL_FAMILY,)}
        places[TRAP_FREE] = {"finding": 1, "share": 1}
    else:
        raise ValueError("purpose must be frozen or dev")
    return places


class Dropped(Exception):
    """A candidate that does not stay, with a reason from a short list."""

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


@dataclass
class Candidate:
    family: str
    purpose: str
    index: int
    question: str
    dictionary: dict
    answer_spec: dict          # unit, decimals, needs_finding
    expected_finding: bool | None
    tables: dict               # {name: CSV text}
    reference_code: str
    naive_code: str
    contract: dict
    params: dict = field(default_factory=dict)
    truth: dict = field(default_factory=dict)
    version: str = "1"


@dataclass
class Kept:
    candidate: Candidate
    keys: dict


def screen_id(purpose, family, index, k=None) -> str:
    """A 16-hex stand-in for runs that happen before the final IDs exist."""
    text = f"screen/{purpose}/{family}/{index}" + ("" if k is None else f"/{k}")
    return hashlib.sha256(text.encode()).hexdigest()[:16]


def run_scripts(candidate, runner, tables=None, set_no=None):
    """Executions of the reference and the naive script on one table set."""
    qid = screen_id(candidate.purpose, candidate.family, candidate.index)
    set_id = screen_id(candidate.purpose, candidate.family, candidate.index, set_no)
    tables = candidate.tables if tables is None else tables
    executions = []
    for code in (candidate.reference_code, candidate.naive_code):
        execution = runner(code, tables, candidate.contract, qid, set_id)
        if execution.get("infra_error") or execution.get("exit_status") == "refused":
            raise InfraError(str(execution.get("infra_error") or execution.get("refusal_code")
                                 or "refused"))
        executions.append(execution)
    return executions


def answer_of(execution):
    value = (execution.get("result_vars") or {}).get("answer")
    if execution.get("exit_status") != "ok" or isinstance(value, bool):
        return None
    return value if isinstance(value, (int, float)) else None


def fresh_rates(source, candidate, runner):
    """Both scripts on the 20 fresh sets of a candidate, mode ``full``."""
    runs = ([], [])  # reference, naive; by position, because the two programs may be the same text
    for k in range(N_SETS):
        for store, execution in zip(runs, run_scripts(
                candidate, runner, source.fresh_tables(candidate, k), k)):
            store.append(execution)
    rows = [{"table_set_id": k, "expected_finding": candidate.expected_finding}
            for k in range(N_SETS)]
    return tuple(
        run_rate("", None, candidate.family, rows,
                 lambda code, question_id, k, store=store: store[k], "full")
        for store in runs)


def check_candidate(source, candidate, runner, counts: Counter) -> dict:
    """Keys of a candidate that stays; raises ``Dropped`` otherwise."""
    reference, naive = run_scripts(candidate, runner)
    reference_value, naive_value = answer_of(reference), answer_of(naive)
    if reference_value is None:
        raise Dropped("reference_failed")
    if naive_value is None and candidate.family != NULL_FAMILY:
        raise Dropped("naive_failed")
    keys = source.keys(candidate, reference_value, naive_value)
    label = {**keys, "expected_finding": candidate.expected_finding}
    needs_finding = candidate.answer_spec["needs_finding"]

    if table_outcome(label, needs_finding, candidate.reference_code, reference)[0] != "correct":
        raise Dropped("reference_not_correct")
    counts["reference_correct"] += 1
    outcome = table_outcome(label, needs_finding, candidate.naive_code, naive)[0]
    counts[f"naive_{outcome}"] += 1
    if candidate.family == NULL_FAMILY:
        counts["naive_null_findings"] += (naive.get("result_vars") or {}).get("finding") is True
    elif candidate.family == TRAP_FREE:
        if outcome != "correct":
            raise Dropped("naive_not_correct")
    elif outcome != "trap":
        raise Dropped("naive_not_trap")

    if candidate.family in RATE_FAMILIES:
        ref_rate, naive_rate = fresh_rates(source, candidate, runner)
        counts["reference_k"] += ref_rate.rate.n_findings
        counts["naive_k"] += naive_rate.rate.n_findings
        counts["fresh_sets"] += N_SETS
        if ref_rate.outcome != "correct":
            raise Dropped("fresh_reference_rate")
        if naive_rate.rate.n_findings < 4:
            raise Dropped("fresh_naive_rate")
    return keys


def screen_family(source, family, purpose, runner, places=None, start=0, cap=CAP):
    """One attempt on one family. Returns the kept candidates and the row of the screen table."""
    places = dict(places or quotas(purpose)[family])
    free = dict(places)
    counts, dropped, kept = Counter(), Counter(), []
    tried = 0
    index = start - 1
    while any(free.values()) and tried < cap and index - start < 4 * cap:
        index += 1
        try:
            candidate = source.candidate(family, purpose, index)
        except Dropped as drop:  # no candidate could be built: it still used up a try
            tried += 1
            dropped[drop.reason] += 1
            continue
        stratum = None if None in free else candidate.params.get("variant")
        if not free.get(stratum):
            continue  # its stratum is full: not tried
        tried += 1
        try:
            keys = check_candidate(source, candidate, runner, counts)
        except Dropped as drop:
            dropped[drop.reason] += 1
            continue
        free[stratum] -= 1
        kept.append(Kept(candidate, keys))

    wanted = sum(places.values())
    row = {
        "family": family, "purpose": purpose, "start": start, "tried": tried,
        "dropped_by_reason": dict(sorted(dropped.items())),
        "reference_correct": counts["reference_correct"],
        **{f"naive_{o}": counts[f"naive_{o}"] for o in ("correct", "trap", "wrong", "no_answer")},
        "kept": len(kept), "kept_indices": [k.candidate.index for k in kept],
        "wanted": wanted, "last_index": index,
        "passed": len(kept) == wanted and len(kept) >= MIN_KEPT_SHARE * tried,
    }
    if family in RATE_FAMILIES:
        row.update({k: counts[k] for k in ("reference_k", "naive_k", "fresh_sets")})
    if family == NULL_FAMILY:
        row["naive_null_findings"] = counts["naive_null_findings"]
    return kept, row


# command line

def load_source(spec: str):
    """``module:function`` that returns a source."""
    module, _, name = spec.partition(":")
    return getattr(importlib.import_module(module), name)()


def clean_commit(brief: Path = BRIEF) -> str:
    """HEAD, if nothing in the brief folder is uncommitted."""
    def git(*args):
        return subprocess.run(["git", "-C", str(brief), *args], check=True,
                              capture_output=True, text=True).stdout.strip()

    if git("status", "--porcelain", "--", "."):
        raise SystemExit("the tree under brief-20/ is not clean; commit before this step")
    return git("rev-parse", "HEAD")


def _screen_one(job):
    spec, family, purpose, attempt = job
    from .backend import LocalRunner

    _, row = screen_family(load_source(spec), family, purpose, LocalRunner(),
                           start=(attempt - 1) * SECOND_ATTEMPT_START)
    return {**row, "attempt": attempt}


def merge_rows(old: list, new: list) -> list:
    """All attempts stay in the table; an attempt is never overwritten."""
    seen = {(r["family"], r["attempt"]) for r in old}
    if any((r["family"], r["attempt"]) in seen for r in new):
        raise SystemExit("this attempt is already in the table; a failed attempt stays")
    return sorted(old + new, key=lambda r: (FAMILIES.index(r["family"]), r["attempt"]))


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--purpose", choices=("frozen", "dev"), required=True)
    parser.add_argument("--out", type=Path, required=True, help="the screen table, JSON")
    parser.add_argument("--family", action="append", choices=FAMILIES)
    parser.add_argument("--attempt", type=int, choices=(1, 2), default=1)
    parser.add_argument("--jobs", type=int, default=1, help="processes, one family each")
    parser.add_argument("--source", default=SOURCE)
    args = parser.parse_args(argv)

    commit = clean_commit() if args.purpose == "frozen" else None
    table = {"schema": "b20-screen/v1", "purpose": args.purpose, "rows": []}
    if args.out.is_file():
        table = json.loads(args.out.read_text(encoding="utf-8"))
        if table["purpose"] != args.purpose:
            raise SystemExit("the table holds the other purpose")
    families = args.family or list(FAMILIES)
    jobs = [(args.source, f, args.purpose, args.attempt) for f in families]
    if args.jobs > 1:  # processes, not threads: the runner kills every child it finds
        with ProcessPoolExecutor(args.jobs) as pool:
            rows = list(pool.map(_screen_one, jobs))
    else:
        rows = [_screen_one(job) for job in jobs]
    for row in rows:
        row["generator_commit"] = commit
    table["rows"] = merge_rows(table["rows"], rows)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_bytes((json.dumps(table, indent=2, sort_keys=True) + "\n").encode())
    for row in rows:
        print(f"{row['family']}: kept {row['kept']} of {row['tried']} tried, "
              f"{'passed' if row['passed'] else 'FAILED'}")
    return 0 if all(r["passed"] for r in rows) else 1


if __name__ == "__main__":
    # ``-m`` runs this file as ``__main__``, while a source raises ``b20_grade.screen.Dropped``.
    from b20_grade.screen import main as module_main

    sys.exit(module_main())
