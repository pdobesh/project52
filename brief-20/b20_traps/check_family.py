"""One command that says whether a family is done (traps/README.md, section 9).

    python -m b20_traps.check_family <family> [--n 20] [--rates 400]

Scripts run in this process (`inproc`); the run on the `local` backend is not part of this check.
"""

import argparse
import json
import math
import re
import statistics
import sys
import time
import warnings
from pathlib import Path

from . import family as fam
from .csvout import csv_bytes
from .inproc import run_program
from .leak import program_text

HERE = Path(__file__).resolve().parent
# Cards of the plan; used only while bands.yaml (phase 5) is absent.
CARD_T = {"simpson_reversal": ("abs", 1.5), "confounding": ("abs", 0.3), "collider": ("abs", 0.04),
          "regression_to_mean": ("abs", 0.6), "multiple_testing": ("abs", 0.3),
          "optional_stopping": ("abs", 0.15)}
WORDS = fam.FAMILIES + (
    "trap", "naive", "mistake", "label", "truth", "seed", "simpson", "confound", "collider",
    "regression to", "multiple test", "optional stop", "survivor", "duplicate", "unit mix",
    "sentinel", "censor", "pseudo", "null effect")
MUTABLE = ("drop_filter", "wrong_denominator", "wrong_group_key", "skip_unit_conversion")


def band_t(name, reference):
    path = HERE / "bands.yaml"
    kind, t = CARD_T.get(name, (None, None))
    if path.is_file():
        import yaml

        entry = yaml.safe_load(path.read_text(encoding="utf-8")).get(name)
        if entry:
            kind, t = entry["kind"], entry["t"]
    if kind == "abs":
        return t
    if kind == "rel":
        return round(t * abs(reference), 6)
    raise ValueError(f"no band for {name} (kind {kind})")


def mutate(source, kind, spec):
    """The reference with the one statement after `# site: <kind>` replaced."""
    lines = source.split("\n")
    at = [line.strip() for line in lines].index(f"# site: {kind}") + 1
    indent = lines[at][: len(lines[at]) - len(lines[at].lstrip())]
    if kind in ("drop_filter", "skip_unit_conversion"):
        new = "pass"
    elif kind == "wrong_denominator":
        new = "DENOM = ROWS_ALL"
    elif kind == "wrong_group_key":
        key = spec["surrogate_key"]
        new = (f"GROUP_KEY, GROUP_A, GROUP_B = {key['column'].split('.')[-1]!r}, "
               f"{key['a']!r}, {key['b']!r}")
    else:
        raise ValueError(f"no rule here for {kind}")
    lines[at] = indent + new
    return "\n".join(lines)


def leak_words():
    path = HERE / "leak_words.txt"
    words = set(WORDS)
    if path.is_file():
        words |= {w.strip() for w in path.read_text(encoding="utf-8").splitlines()
                  if w.strip() and not w.startswith("#")}
    return sorted(words)


def _values(node):
    """Every string of a JSON value; keys are the same in all families and are not scanned."""
    if isinstance(node, str):
        yield node
    elif isinstance(node, dict):
        for value in node.values():
            yield from _values(value)
    elif isinstance(node, list):
        for value in node:
            yield from _values(value)


def leaks(texts):
    patterns = [(w, re.compile(r"[ _-]?".join(map(re.escape, re.split(r"[ _-]", w.lower())))))
                for w in leak_words()]
    return sorted({f"{where}: {word}" for where, text in texts
                   for word, pattern in patterns if pattern.search(text.lower())})


def run(source, tables):
    start = time.monotonic()
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        result = run_program(source, tables)
    return result, time.monotonic() - start


def draw(module, purpose, index):
    c = fam.candidate(module, purpose, index)
    return c, {name: csv_bytes(frame) for name, frame in c.tables.items()}


def check(name, n=20, rates=0):
    """(errors, report lines)."""
    errors = fam.check_layout(name)
    if errors:
        return errors, []
    from b20_exec.contract import validate

    module = fam.load_family(name)
    mutation = json.loads((fam.TRAPS / name / "mutation.json").read_text(encoding="utf-8"))
    kinds = [k for k in mutation["types"] if k in MUTABLE]
    reference, naive = fam.program(name, "reference"), fam.program(name, "naive")
    left = {k: 0 for k in kinds}
    differences, lines, slowest = [], [], 0.0
    found = set()
    for index in range(n):
        c, tables = draw(module, "dev", index)
        if draw(module, "dev", index)[1] != tables:
            errors.append(f"candidate {index}: two generations give different bytes")
        if sum(map(len, tables.values())) > 1_000_000:
            errors.append(f"candidate {index}: tables over 1 MB")
        rows = {k: v.count(b"\n") - 1 for k, v in tables.items()}
        for table, want in module.ROWS.items():
            low, high = want if isinstance(want, tuple) else (want, want)
            if not low <= rows.get(table, -1) <= high:
                errors.append(f"candidate {index}: {table} has {rows.get(table)} rows")
        if module.FRESH and sum(rows.values()) > 2000:
            errors.append(f"candidate {index}: a fresh set is over 2,000 rows")
        ref, ref_s = run(reference, tables)
        bad, bad_s = run(naive, tables)
        slowest = max(slowest, ref_s, bad_s)
        needs = c.answer_spec["needs_finding"]
        if needs != (c.truth["expected_finding"] is not None):
            errors.append(f"candidate {index}: needs_finding and expected_finding disagree")
        for which, result in (("reference", ref), ("naive", bad)):
            if needs and not isinstance(result.get("finding"), bool):
                errors.append(f"candidate {index}: {which} emits no finding")
        for naive_flag in (False, True):
            contract = fam.contract_for(name, c.params, naive=naive_flag)
            if contract is not None and validate(contract, c.dictionary):
                errors.append(f"contract (naive={naive_flag}): {validate(contract, c.dictionary)}")
        value = ref["answer"]
        t = band_t(name, value)
        gap = abs(bad["answer"] - value)
        if module.MISTAKE_NAME and not module.FRESH and gap < 3 * t:
            errors.append(f"candidate {index}: |naive - reference| = {gap:.4f} < 3t = {3 * t:.4f}")
        if c.truth["value"] is not None:
            differences.append(value - c.truth["value"])
        out = []
        for kind in kinds:
            try:
                changed = run(mutate(reference, kind, mutation), tables)[0]["answer"]
                moved = abs(changed - value) > t
            except Exception as problem:  # a crashed mutant does not count
                changed, moved = type(problem).__name__, False
            left[kind] += moved
            out.append(f"{kind}={changed}")
        lines.append(f"{index:2d} ref={value} naive={bad['answer']} gap/t={gap / t:.1f} "
                     + " ".join(out))
        texts = [("question", c.question)]
        texts += [("dictionary", s) for s in _values(c.dictionary)]
        texts += [("column", ",".join(f.columns)) for f in c.tables.values()]
        texts += [("table name", k) for k in c.tables]
        found.update(leaks(texts))
        if set(c.dictionary) != set(fam.DICTIONARY_KEYS):
            errors.append("the dictionary does not have exactly the common keys")
        described = {t_["name"]: [col["name"] for col in t_["columns"]]
                     for t_ in c.dictionary["tables"]}
        if described != {k: list(f.columns) for k, f in c.tables.items()}:
            errors.append("the dictionary does not describe the tables and columns in order")
    for path in sorted((fam.TRAPS / name).iterdir()):
        if path.suffix == ".py" and path.stem != "generator":
            code = path.read_text(encoding="utf-8")
            found.update(leaks([(path.name, program_text(code))]))
        elif path.name.startswith("contract"):
            contract = json.loads(path.read_text(encoding="utf-8"))
            found.update(leaks([(path.name, s) for s in _values(contract)]))
    errors += [f"leak word in {entry}" for entry in sorted(found)]
    if len(differences) >= 10:  # fewer give no usable standard error
        mean = statistics.fmean(differences)
        se = statistics.stdev(differences) / math.sqrt(len(differences))
        lines.append(f"reference - truth: mean {mean:.5f}, standard error {se:.5f}")
        if abs(mean) > 3 * se + 1e-6:
            errors.append("the reference is biased against the process truth")
    for kind, count in left.items():
        lines.append(f"{kind}: leaves the band in {count} of {n}")
        if count < math.ceil(0.9 * n):
            errors.append(f"{kind} leaves the band in only {count} of {n}")
    lines.append(f"slowest script {slowest:.2f} s")
    if slowest >= 10:
        errors.append("a script needs 10 s or more")
    if rates and module.FRESH:
        counts = [0, 0]
        for index in range(rates):
            _, tables = draw(module, "dev", index)
            for slot, source in enumerate((reference, naive)):
                counts[slot] += run(source, tables)[0].get("finding") is True
        lines.append(f"findings on {rates} dev sets: reference {counts[0]}, naive {counts[1]}")
        if not 0.01 <= counts[0] / rates <= 0.08:
            errors.append(f"reference finding rate {counts[0]}/{rates} outside 1 to 8 %")
        if counts[1] / rates < 0.50:
            errors.append(f"naive finding rate {counts[1]}/{rates} under 50 %")
    return sorted(set(errors)), lines


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("family", choices=fam.FAMILIES)
    parser.add_argument("--n", type=int, default=20)
    parser.add_argument("--rates", type=int, default=0)
    args = parser.parse_args(argv)
    errors, lines = check(args.family, args.n, args.rates)
    print("\n".join(lines))
    print("\n".join(f"FAIL {e}" for e in errors) or f"OK {args.family}")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
