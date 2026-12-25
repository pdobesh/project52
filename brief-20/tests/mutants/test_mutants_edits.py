import ast
import difflib
import hashlib
import subprocess

import pytest

from b20_traps import family as fam
from b20_traps import mutate
from b20_traps.csvout import csv_bytes
from b20_traps.inproc import run_program

FAMILIES = mutate.family_names()
NO_NAMED = {"trap_free", "null_effect"}
# The target table of the plan (phase 7, point 11): the edit types of each family.
PLAN = {
    "simpson_reversal": "123", "confounding": "123", "collider": "134", "regression_to_mean": "134",
    "multiple_testing": "1236", "optional_stopping": "123", "survivorship": "123",
    "duplicate_leakage": "123", "unit_mixup": "123", "sentinel_outliers": "134", "censoring": "1345",
    "pseudo_replication": "1346", "trap_free": "1234", "null_effect": "12346",
}


def test_the_edit_list():
    types = mutate.load_edits()["types"]
    assert [t["number"] for t in types] == list(range(7))
    assert [t["type"] for t in types] == [
        "named_mistake", "drop_filter", "wrong_denominator", "wrong_group_key",
        "skip_unit_conversion", "ignore_censoring", "repeat_until_significant"]
    assert {t["type"] for t in types if not t["dev"]} == {"wrong_denominator", "repeat_until_significant"}


def test_applicability_matches_the_plan():
    order = mutate.edit_types()
    got = {name: "".join(str(order.index(t) + 1) for t in mutate.mutant_codes(name))
           for name in FAMILIES}
    assert got == PLAN
    for name, types in got.items():
        assert len(types) >= (3 if name in NO_NAMED else 2), name


@pytest.mark.parametrize("name", FAMILIES)
def test_only_the_marked_statement_changes(name):
    source = fam.program(name)
    for kind, code in mutate.mutant_codes(name).items():
        ast.parse(code)
        ops = [o for o in difflib.SequenceMatcher(
            None, source.split("\n"), code.split("\n"), autojunk=False).get_opcodes() if o[0] != "equal"]
        assert len(ops) == 1, (kind, ops)
        start = ops[0][1]
        assert source.split("\n")[start - 1].strip() == f"# site: {kind}", kind


def test_committed_programs_can_be_made_again():
    assert mutate.build(check=True) == []


@pytest.mark.parametrize("name", FAMILIES)
def test_every_mutant_runs(name):
    drawn = fam.candidate(fam.load_family(name), "dev", 0)
    tables = {k: csv_bytes(v) for k, v in drawn.tables.items()}
    for kind, code in mutate.mutant_codes(name).items():
        assert "answer" in run_program(code, tables), kind


SITE = "import b20_rt\ndf = 1\nROWS_ALL = len([1])\n# site: {}\n{}\n"


@pytest.mark.parametrize("kind, statement", [
    ("drop_filter", "kept = b20_rt.drop(df, df, 'x')"),
    ("drop_filter", "df = df[df > 0]"),
    ("skip_unit_conversion", 'df["m"] = df["s"] / 60'),
    ("wrong_denominator", "n = len(df)"),
    ("wrong_group_key", "KEY = 'a'"),
    ("ignore_censoring", "event = df"),
    ("repeat_until_significant", "STAT = run_test(df)"),
    ("wrong_denominator", "DENOM = 2; x = 1"),
    ("wrong_denominator", "x = 1\nDENOM = 2"),
])
def test_a_site_of_another_shape_is_an_error(kind, statement):
    with pytest.raises(mutate.MutantError):
        mutate.apply_edit(SITE.format(kind, statement), kind, alpha=0.05,
                          surrogate={"column": "t.c", "a": 1, "b": 2})


def test_a_missing_or_second_marker_is_an_error():
    good = SITE.format("wrong_denominator", "DENOM = 2")
    assert "DENOM = ROWS_ALL" in mutate.apply_edit(good, "wrong_denominator")
    for source in (good.replace("# site: wrong_denominator\n", ""),
                   good + "# site: wrong_denominator\nDENOM = 3\n"):
        with pytest.raises(mutate.MutantError):
            mutate.apply_edit(source, "wrong_denominator")


def test_repeat_stops_at_the_first_significance():
    source = ("seen = []\ndef run_test(frame):\n    seen.append(len(frame.rows))\n"
              "    return len(frame.rows), 0.01 if len(frame.rows) >= 30 else 0.9\n"
              "# site: repeat_until_significant\nSTAT, P = run_test(df)\n")
    code = mutate.apply_edit(source, "repeat_until_significant", alpha=0.05)

    class Frame:
        def __init__(self, rows):
            self.rows = rows
            self.iloc = self

        def __len__(self):
            return len(self.rows)

        def __getitem__(self, key):
            return Frame(self.rows[key])

    scope = {"df": Frame(list(range(101)))}
    exec(code, scope)
    assert scope["seen"] == [6, 11, 16, 21, 26, 31] and scope["STAT"] == 31


def test_the_edit_list_is_in_history_before_the_verification_layer():
    """Commits are found by path, because a rebase changes their hashes."""
    def git(*args):
        return subprocess.run(["git", *args], cwd=mutate.ROOT, capture_output=True, text=True,
                              timeout=60)

    if git("rev-parse", "--is-shallow-repository").stdout.strip() != "false":
        pytest.skip("not run: the checkout is shallow or there is no Git")
    added = {}
    for key, path in (("edits", "mutants/edits-v1.json"), ("script", "b20_traps/mutate.py"),
                      ("layer", "b20_verify")):
        found = git("log", "--diff-filter=A", "--format=%H", "--", path).stdout.split()
        if not found:
            pytest.skip(f"not run: {path} is not committed yet")
        added[key] = found[-1]
    for key in ("edits", "script"):
        assert added[key] != added["layer"]
        assert git("merge-base", "--is-ancestor", added[key], added["layer"]).returncode == 0


def test_evidence_rows_are_consistent():
    files = sorted((mutate.ROOT / "results" / "detail").glob("mutants-*.ndjson"))
    if not files:
        pytest.skip("not run: there is no evidence yet (the set is not frozen)")
    digests = {hashlib.sha256(p.read_bytes()).hexdigest()
               for pattern in ("mutants/*/*.py", "traps/*/naive.py") for p in mutate.ROOT.glob(pattern)}
    for path in files:
        rows = mutate.read_ndjson(path)
        assert len({(r["task_id"], r["type"]) for r in rows}) == len(rows)
        assert all(tuple(sorted(r)) == tuple(sorted(mutate.ROW_FIELDS)) for r in rows)
        assert {r["code_sha256"] for r in rows} <= digests
