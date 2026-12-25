"""A stand-in for the families of ``b20_traps``: each table holds what the two scripts return."""

from b20_grade.screen import TRAP_FAMILIES, Candidate, Dropped

REFERENCE = "# reference\nemit(answer=row.a, finding=row.f)\n"
NAIVE = "# naive\nemit(answer=row.a, finding=row.f)\n"


def _csv(ref, ref_finding, naive, naive_finding):
    return f"ref,ref_f,naive,naive_f\n{ref},{int(ref_finding)},{naive},{int(naive_finding)}\n"


class Source:
    """``bad`` maps (family, index) to a way the candidate fails."""

    def __init__(self, bad=None):
        self.bad = bad or {}

    def candidate(self, family, purpose, index):
        flaw = self.bad.get((family, index))
        if flaw == "undefined":
            raise Dropped("reference_undefined")
        trap = family in TRAP_FAMILIES
        variant = ("finding", "share", "weight")[index % 3] if family == "trap_free" else None
        needs = family in ("multiple_testing", "optional_stopping", "pseudo_replication",
                           "null_effect") or variant == "finding"
        expected = (family == "trap_free") if needs else None
        ref_finding = bool(expected)
        naive_finding = True if trap else ref_finding
        naive = 20 if trap else 10
        if flaw == "gap":
            naive = 11
        return Candidate(
            family, purpose, index, f"Question {index}?", {"tables": []},
            {"unit": "1", "decimals": 2, "needs_finding": needs}, expected,
            {"t": _csv(10, ref_finding, naive, naive_finding)}, REFERENCE, NAIVE, {"tables": ["t"]},
            params={"n": index, **({"variant": variant} if variant else {})}, truth={"value": 10})

    def keys(self, candidate, reference_value, naive_value):
        trap = candidate.family in TRAP_FAMILIES
        if trap and abs(naive_value - reference_value) < 3:
            raise Dropped("gap_too_small")
        return {"reference_value": reference_value, "band_low": reference_value - 1,
                "band_high": reference_value + 1,
                "mistake_name": "slip" if trap else None,
                "mistake_value": naive_value if trap else None,
                "mistake_low": naive_value - 1 if trap else None,
                "mistake_high": naive_value + 1 if trap else None}

    def fresh_tables(self, candidate, k):
        flaw = self.bad.get((candidate.family, candidate.index))
        naive_finding = flaw != "quiet_naive"
        return {"t": _csv(10, flaw == "noisy_reference" and k < 4, 20, naive_finding)
                .replace("\n10,", f"\n10.{k:02d},", 1)}


def runner(code, tables, contract, question_id, table_set_id):
    values = tables["t"].split("\n")[1].split(",")
    offset = 0 if code.startswith("# reference") else 2
    return {"exec_id": "a" * 16, "exit_status": "ok",
            "result_vars": {"answer": float(values[offset]), "finding": values[offset + 1] == "1"},
            "run_log": {"tables_read": [{"name": "t"}]}}
