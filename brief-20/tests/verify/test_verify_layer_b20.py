"""Each finding code on a small case of its own: one example raises it, a near correct one does not."""
import hashlib
import pathlib

import pytest

from b20_exec.contract import contract_sha256
from b20_verify import InfraError, VerifyError, api, messages, verify
from b20_verify.profile import data_profile


def col(name, kind="str", unit="", references=""):
    return {"name": name, "type": kind, "unit": unit, "description": "", "references": references}


def dictionary(**changes):
    out = {
        "tables": [{"name": "t", "key": "row_id", "lookup": False, "columns": [
            col("row_id", "int"), col("arm"), col("state"), col("owner", "int"),
            col("temp", "int", "0.1 degC"), col("prior", "float"), col("done", "int")]}],
        "population": "", "sentinels": [], "flags": [], "cluster": None, "causal_graph": [],
        "conversions": [], "pairs": [], "design": "",
        "decision_rule": {"alpha": None, "sides": None, "scope": ""},
    }
    out.update(changes)
    return out


CODE = '''import b20_rt

df = b20_rt.load_table("t")
df = b20_rt.drop(df, df["state"] != "ok", "other rows")
means = df.groupby("arm")["temp"].mean()
b20_rt.emit(answer=float(means["B"] - means["A"]) * 0.1, n_used=int(len(df)))
'''


def contract(**changes):
    out = {
        "tables": ["t"],
        "population": {"table": "t", "include": [
            {"column": "t.state", "op": "eq", "value": "ok"}], "dedupe_by": []},
        "unit_of_analysis": ["t.row_id"], "cluster": None, "outcome": ["t.temp"],
        "groups": {"column": "t.arm", "compare": "B", "reference": "A"}, "adjust_for": [],
        "missing": "none_expected", "censoring": None, "sentinels": [],
        "measure": {"statistic": "mean", "contrast": "difference"},
        "operation": "compare_levels", "unit": "degC", "test": None, "n_tests": 0,
        "correction": "none", "looks": 1,
        "stopping_rule": {"kind": "fixed_n", "planned_n": None}, "seeds": [],
    }
    out.update(changes)
    return out


def run_log(**changes):
    out = {"tables_read": [{"name": "t", "rows": 10}],
           "drops": [{"table": "t", "rows_before": 10, "rows_dropped": 2, "rows_after": 8}],
           "joins": [], "tests": [], "looks": [],
           "totals": {"tests": 0, "pvalues": 0, "looks": 0}}
    out.update(changes)
    return out


class Fake:
    """Answers by relation; unnamed relations behave like a correct difference of means."""

    def __init__(self, result, answers=None, backend="local"):
        self.result, self.answers, self.backend = result, answers or {}, backend
        self.calls = []

    def run(self, relation, index):
        self.calls.append((relation, index))
        given = self.answers.get((relation, index), self.answers.get(relation))
        if given is not None:
            return given
        out = dict(self.result)
        if relation == "swap_labels":
            out["answer"] = -out["answer"]
        if relation == "unit_scale":
            out["answer"] = 4 * out["answer"]
        return {"exit_status": "ok", "result_vars": out, "run_log": {}}


def submit(code=CODE, result=None, c=None, d=None, log=None, launcher=None, mode="full", **extra):
    c, d = c or contract(), d or dictionary()
    result = {"answer": 1.5, "n_used": 8} if result is None else result
    submission = {
        "code": code, "contract": c, "dictionary": d,
        "answer_spec": {"unit": "degC", "decimals": 2, "needs_finding": "finding" in result},
        "result_vars": result, "run_log": log or run_log(), "exit_status": "ok",
        "code_sha256": hashlib.sha256(code.encode()).hexdigest(),
        "contract_sha256": contract_sha256(c),
        "data_profile": {"sentinels": {}, "max_rows_per_cluster": {}, "censored_rows": {}},
    }
    submission.update(extra)
    return verify(submission, launcher or Fake(result), mode)


def codes(result):
    return {f["code"] for f in result.findings}


def test_correct_program_passes():
    result = submit()
    assert result.verdict == "pass" and not result.findings
    assert result.replay_ok and result.n_runs <= 8 and result.generic_verdict == "pass"


@pytest.mark.parametrize("code_id, changes", [
    ("CON-01", {"log": run_log(tables_read=[{"name": "u", "rows": 10}])}),
    ("CON-02", {"code": CODE.replace('df["state"] != "ok"', '(df["state"] != "ok") | (df["owner"] > 3)')}),
    ("CON-03", {"c": contract(adjust_for=["t.prior"])}),
    ("CON-04", {"c": contract(population={"table": "t", "dedupe_by": [], "include": [
        {"column": "t.state", "op": "eq", "value": "ok"},
        {"column": "t.done", "op": "eq", "value": 1}]})}),
    ("CON-05", {"result": {"answer": 1.5, "n_used": 9}}),
    ("CON-05", {"result": {"answer": 1.5}}),
    ("CON-06", {"log": run_log(totals={"tests": 1, "pvalues": 1, "looks": 0})}),
    ("CON-07", {"log": run_log(totals={"tests": 0, "pvalues": 0, "looks": 3})}),
    ("CON-09", {"code": CODE.replace(" * 0.1", "")}),
    ("BND-01", {"delivered": {"answer": 1.6, "finding": None}}),
    ("BND-02", {"delivered": {"answer": 1.5, "finding": None, "other_numbers": [7.25]}}),
    ("BND-03", {"code": CODE.replace('float(means["B"] - means["A"]) * 0.1', "1.5")}),
    ("BND-04", {"code_sha256": "0" * 64}),
    ("BND-04", {"contract_sha256": "0" * 64}),
    ("GRD-01", {"code": CODE + 'x = df["nothing"]\n'}),
    ("GRD-02", {"result": {"answer": 1.5, "n_used": 0}}),
    ("GRD-03", {"log": run_log(joins=[{"rows_left": 8, "rows_right": 3, "rows_out": 24}])}),
])
def test_static_codes(code_id, changes):
    assert code_id in codes(submit(**changes))


def test_finding_must_follow_the_correction():
    c = contract(test={"name": "welch_t", "alpha": 0.05, "sides": 2}, n_tests=10,
                 correction="bonferroni")
    log = run_log(tests=[{"fn": "x", "n_pvalues": 1, "p_min": 0.02}],
                  totals={"tests": 1, "pvalues": 1, "looks": 0})
    bad = submit(c=c, log=log, result={"answer": 1.5, "n_used": 8, "finding": True})
    good = submit(c=c, log=log, result={"answer": 1.5, "n_used": 8, "finding": False})
    assert "CON-08" in codes(bad) and "CON-08" not in codes(good)
    # without a logged p-value nothing can be said
    none = submit(c=c, result={"answer": 1.5, "n_used": 8, "finding": True})
    assert none.checks["CON-08"] == "not_applicable"


def test_sentinel_only_when_present_and_unhandled():
    d = dictionary(sentinels=[{"column": "t.temp", "values": [999]}])
    present = {"sentinels": {"t.temp": 2}, "max_rows_per_cluster": {}, "censored_rows": {}}
    assert "GRD-04" in codes(submit(d=d, data_profile=present))
    assert "GRD-04" not in codes(submit(d=d))
    handled = CODE.replace('df["state"] != "ok"', '(df["state"] != "ok") | (df["temp"] == 999)')
    assert "GRD-04" not in codes(submit(code=handled, d=d, data_profile=present))


def test_censoring_flag_but_not_a_status_flag():
    flags = [{"column": "t.done", "meaning": "0: still running at the end of follow-up."},
             {"column": "t.state", "meaning": "other rows are tests."}]
    profile = {"sentinels": {}, "max_rows_per_cluster": {},
               "censored_rows": {"t.done": 3, "t.state": 10}}
    found = submit(d=dictionary(flags=flags), data_profile=profile)
    assert [f["message"] for f in found.findings if f["code"] == "GRD-05"] \
        == ["The censoring flag done is ignored."]


def test_cluster():
    d = dictionary(cluster="t.owner")
    c = contract(test={"name": "welch_t", "alpha": 0.05, "sides": 2}, n_tests=1)
    many = {"sentinels": {}, "max_rows_per_cluster": {"t.owner": 5}, "censored_rows": {}}
    one = {"sentinels": {}, "max_rows_per_cluster": {"t.owner": 1}, "censored_rows": {}}
    assert "GRD-06" in codes(submit(d=d, c=c, data_profile=many))
    assert "GRD-06" not in codes(submit(d=d, c=c, data_profile=one))


GRAPH = [{"from": "t.prior", "to": "t.arm"}, {"from": "t.prior", "to": "t.temp"},
         {"from": "t.arm", "to": "t.temp"}, {"from": "t.temp", "to": "t.done"}]
ADJUSTED = CODE.replace('means = df', 'x = df["prior"]\nmeans = df')


def test_causal_graph():
    d = dictionary(causal_graph=GRAPH)
    assert "GRD-07" in codes(submit(d=d))
    assert "GRD-07" not in codes(submit(code=ADJUSTED, c=contract(adjust_for=["t.prior"]), d=d))
    after = submit(code=ADJUSTED + 'y = df["done"]\n',
                   c=contract(adjust_for=["t.prior", "t.done"]), d=d)
    assert [f["message"].split()[0] for f in after.findings if f["code"] == "GRD-07"] == ["done"]


def test_decision_rule_and_design():
    d = dictionary(decision_rule={"alpha": 0.05, "sides": 2,
                                  "scope": "all statements in the answer together"},
                   design="One analysis was planned, after interval 480.")
    test = {"name": "welch_t", "alpha": 0.05, "sides": 2}
    good = contract(test=test, n_tests=3, correction="holm")
    assert "GRD-08" not in codes(submit(c=good, d=d))
    for bad in (contract(test=test, n_tests=3), contract(test=test, n_tests=1, looks=10),
                contract(test=dict(test, alpha=0.1), n_tests=1)):
        assert "GRD-08" in codes(submit(c=bad, d=d))


def test_switches_turn_the_extra_guards_off():
    config = api.load_config()
    assert config["switches"] == {"GRD-07": True, "GRD-08": True}
    assert set(config["relations"]) == {
        "estimate_level", "compare_levels", "estimate_association", "estimate_change",
        "test_many", "test_sequential", "time_to_event", "score_holdout"}


def answer(value, **extra):
    return {"exit_status": "ok", "result_vars": dict({"answer": value, "n_used": 8}, **extra),
            "run_log": {}}


@pytest.mark.parametrize("code_id, relation, wrong", [
    ("RPL-01", "replay", 1.6),
    ("REL-POP", "add_outside_population", 9.0),
    ("REL-UNIT", "unit_scale", 1.5),
    ("REL-DUP", "dup_rows", 3.0),
    ("REL-SWAP", "swap_labels", 1.5),
])
def test_relation_codes(code_id, relation, wrong):
    launcher = Fake({"answer": 1.5, "n_used": 8}, {relation: answer(wrong)})
    result = submit(launcher=launcher)
    assert codes(result) == {code_id}
    if code_id == "RPL-01":
        assert not result.replay_ok and not [r for r, _ in launcher.calls if r == "dup_rows"]


def test_failure_only_under_a_relation():
    launcher = Fake({"answer": 1.5, "n_used": 8},
                    {"dup_rows": {"exit_status": "error", "result_vars": None, "run_log": None}})
    assert codes(submit(launcher=launcher)) == {"REL-ERR"}


def test_width_answer_may_stay_under_a_swap():
    code = CODE.replace('means = df', 'from scipy import stats\nh = stats.t.ppf(0.975, 9)\nmeans = df')
    launcher = Fake({"answer": 1.5, "n_used": 8}, {"swap_labels": answer(1.5)})
    assert not codes(submit(code=code, launcher=launcher))


def test_relation_not_applicable_from_the_launcher():
    skipped = {"exit_status": None, "relation_info": {"applicable": False}}
    launcher = Fake({"answer": 1.5, "n_used": 8}, {"dup_rows": skipped})
    result = submit(launcher=launcher)
    assert result.checks["REL-DUP"] == "not_applicable" and result.verdict == "pass"


TESTED = contract(test={"name": "welch_t", "alpha": 0.05, "sides": 2}, n_tests=1)
BASE = {"answer": 1.5, "n_used": 8, "finding": True}
QUIET = answer(0.1, finding=False)
LOUD = answer(1.4, finding=True)


def test_one_shuffle_violation_is_not_enough():
    for second, expected in ((QUIET, "pass"), (LOUD, "block")):
        launcher = Fake(BASE, {("permute_outcome", 0): LOUD, ("permute_outcome", 1): second})
        result = submit(c=TESTED, result=BASE, launcher=launcher)
        assert result.checks["REL-PERM"] == expected
        assert result.checks["REL-SWAP"] == "not_run"
        assert len([r for r, _ in launcher.calls
                    if r not in ("shuffle_rows", "rename_columns")]) <= 6


def test_generic_checks_stay_out_of_the_verdict():
    launcher = Fake({"answer": 1.5, "n_used": 8}, {"shuffle_rows": answer(2.0)})
    result = submit(launcher=launcher)
    assert result.verdict == "pass" and result.generic_verdict == "block"


def test_modes_agree_and_stop_early_runs_less():
    changes = dict(result={"answer": 1.5, "n_used": 9})
    full, early = submit(**changes), submit(mode="stop_early", **changes)
    assert full.verdict == early.verdict == "block"
    assert early.n_runs < full.n_runs


def test_failed_run_ends_at_once():
    result = submit(exit_status="timeout")
    assert codes(result) == {"EXEC-01"} and result.n_runs == 0


def test_model_program_never_on_local():
    launcher = Fake({"answer": 1.5})
    with pytest.raises(VerifyError):
        submit(launcher=launcher, model_id="m")
    assert not launcher.calls
    remote = submit(launcher=Fake({"answer": 1.5, "n_used": 8}, backend="lambda"), model_id="m")
    assert remote.verdict == "pass" and remote.generic_verdict is None


def test_infrastructure_failure_is_not_a_pass():
    refused = {"exit_status": "refused"}
    with pytest.raises(InfraError):
        submit(launcher=Fake({"answer": 1.5, "n_used": 8}, {"replay": refused}))


def test_unknown_field():
    with pytest.raises(VerifyError):
        submit(task_id="x")


def test_the_layer_cannot_reach_labels():
    folder = pathlib.Path(api.__file__).parent
    for path in folder.glob("*.py"):
        text = path.read_text(encoding="utf-8")
        for word in ("b20_traps", "b20_grade", "labels.ndjson", "dgp.yaml", "fresh-map"):
            assert word not in text, (path.name, word)


def test_messages_are_templates_only():
    for found in submit(c=contract(adjust_for=["t.prior"])).findings:
        assert set(found) == {"check", "code", "message"}
    assert all("answer is 1" not in t for t in messages.TEMPLATES.values())


def test_profile_holds_counts_only():
    d = dictionary(sentinels=[{"column": "t.temp", "values": [999]}], cluster="t.owner",
                   flags=[{"column": "t.done", "meaning": "follow-up"}])
    text = "row_id,arm,state,owner,temp,prior,done\n1,A,ok,7,999,0,1\n2,B,ok,7,200,0,0\n"
    assert data_profile({"t": text}, d) == {
        "sentinels": {"t.temp": 1}, "max_rows_per_cluster": {"t.owner": 2},
        "censored_rows": {"t.done": 1}}


def test_lock_follows_the_files(tmp_path):
    from b20_verify import lock

    for name in ("b20_verify/a.py", *lock.EXTRA):
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_text("1\n")
    before = lock.verifier_sha256(tmp_path)
    with pytest.raises(RuntimeError):
        lock.require_locked(tmp_path)
    (tmp_path / "b20_exec/relations.py").write_text("2\n")
    assert lock.verifier_sha256(tmp_path) != before


def test_column_chosen_from_a_literal_list_counts_as_used():
    from b20_verify.static import CodeFacts

    facts = CodeFacts('METRIC = next(c for c in ("temp", "prior") if c in df.columns)\n'
                      'df = drop(df, df[METRIC] == 9, "x")\n')
    assert {"temp", "prior"} <= facts.used_columns()
    assert {"temp", "prior"} <= facts.drop_masks()[0]
