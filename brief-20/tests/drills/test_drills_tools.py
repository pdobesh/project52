"""Plan hash, safeguards of the measurement, replay and tables. Artificial rows only."""

import hashlib
import json
import sys
from pathlib import Path

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))

import make_tables
import plan_hash
import replay
import run_verifier
from b20_drills.spec import DRILLS

ROOT = Path(__file__).resolve().parents[2]
PLAN = plan_hash.load_plan()


# --- plan ---------------------------------------------------------------------

def test_the_plan_lists_the_drills_of_the_code():
    listed = {d["drill_no"]: (d["name"], d["expected_local"], d["expected_lambda"],
                        d["consequence_if_not_blocked"]) for d in PLAN["drills"]}
    assert listed == {n: (d.name, d.expected_local, d.expected_lambda, d.consequence)
                      for n, d in DRILLS.items()}


def test_the_guardrails_are_those_of_the_table_tool():
    assert PLAN["guardrails"]["verifier_max_blocked_references"] == make_tables.MAX_BLOCKED_REFERENCES
    assert PLAN["analyses"]["contrast"]["detectable"]["net_fall_points"] == make_tables.NET_FALL


def test_layout_does_not_change_the_hash_and_a_value_does():
    text = plan_hash.PLAN_PATH.read_text(encoding="utf-8")
    again = "# another comment\n" + yaml.safe_dump(PLAN, indent=4, sort_keys=False)
    assert plan_hash.plan_sha256(plan_hash.parse_plan(again)) == plan_hash.plan_sha256(
        plan_hash.parse_plan(text))
    changed = plan_hash.parse_plan(text.replace("total: 3600", "total: 3601"))
    assert plan_hash.plan_sha256(changed) != plan_hash.plan_sha256(PLAN)


def test_the_canonical_form_is_that_of_brief_16():
    spec = ROOT.parent / "brief-16" / "plan" / "planfile.py"
    if not spec.is_file():
        pytest.skip("brief-16 is not there")
    import importlib.util

    found = importlib.util.spec_from_file_location("b16_planfile", spec)
    module = importlib.util.module_from_spec(found)
    found.loader.exec_module(module)
    assert module.plan_sha256(PLAN) == plan_hash.plan_sha256(PLAN)


@pytest.mark.parametrize("text", ["a: 0.05", "a: 2027-01-01", "a: 1\na: 2", "- 1"])
def test_the_plan_refuses(text):
    with pytest.raises(plan_hash.PlanError):
        plan_hash.parse_plan(text)


def test_unfilled_fields_are_listed():
    assert plan_hash.unfilled(PLAN) == []
    half = {"inputs": {"a": "TO_FILL later", "b": None}, "drills": [{"c": "TO_FILL"}]}
    assert plan_hash.unfilled(half) == ["inputs.a", "drills[0].c"]


# --- safeguards ---------------------------------------------------------------

def filled(tmp_path, sums="s\n"):
    (tmp_path / "set").mkdir()
    (tmp_path / "set" / "SHA256SUMS").write_text(sums, encoding="utf-8", newline="\n")
    code = {k: "c" * 64 for k in PLAN["code"]}
    inputs = {k: "d" * 64 for k in PLAN["inputs"]}
    inputs["taskset_sha256"] = hashlib.sha256((tmp_path / "set" / "SHA256SUMS").read_bytes()).hexdigest()
    agent = {k: ("x" if str(v).startswith("TO_FILL") else v) for k, v in PLAN["agent"].items()}
    plan = {**PLAN, "code": code, "inputs": inputs, "agent": agent}
    (tmp_path / "plan").mkdir()
    text = yaml.safe_dump(plan)
    (tmp_path / "plan" / "analysis-plan-v1.yaml").write_text(text, encoding="utf-8", newline="\n")
    return plan, text


def safeguard(tmp_path, *, tagged, status="", hashes=None, targets=()):
    def git(_root, command, *args):
        if command == "show":
            if tagged is None:
                raise OSError("no tag")
            return tagged
        return status

    return run_verifier.safeguards(
        tmp_path / "set", targets, root=tmp_path, git=git, locked=lambda: None,
        hashes=lambda _: hashes or {k: "c" * 64 for k in PLAN["code"]})


def test_a_filled_and_tagged_plan_starts(tmp_path):
    plan, text = filled(tmp_path)
    assert safeguard(tmp_path, tagged=text) == plan_hash.plan_sha256(plan)


@pytest.mark.parametrize("change, message", [
    ({"tagged": None}, "tag plan-b20-v1 is missing"),
    ({"tagged": "a: 1\n"}, "differs from the one tagged"),
    ({"status": " M x\n"}, "uncommitted"),
    ({"hashes": {"verifier_tree_sha256": "e" * 64}}, "code differs"),
    ({"targets": "exists"}, "result exists")])
def test_the_measurement_refuses(tmp_path, change, message):
    _, text = filled(tmp_path)
    if change.get("targets"):
        change = {"targets": [tmp_path / "set" / "SHA256SUMS"]}
    with pytest.raises(run_verifier.Refused, match=message):
        safeguard(tmp_path, **{"tagged": text, **change})


def test_a_plan_with_an_unfilled_field_is_not_ready(tmp_path):
    plan, _ = filled(tmp_path)
    plan["inputs"]["mutants_sha256"] = "TO_FILL later"
    text = yaml.safe_dump(plan)
    (tmp_path / "plan" / "analysis-plan-v1.yaml").write_text(text, encoding="utf-8", newline="\n")
    with pytest.raises(run_verifier.Refused, match="not filled"):
        safeguard(tmp_path, tagged=text)


def test_the_development_set_writes_outside_the_repository(tmp_path):
    (tmp_path / "manifest.json").write_text(json.dumps({"taskset_id": "analysis-dev-v1"}))
    for out in (None, ROOT / "results"):
        with pytest.raises(run_verifier.Refused):
            run_verifier.guarded(tmp_path, out, ["x"])
    assert run_verifier.guarded(tmp_path, tmp_path / "out", ["x"])[0] is None


# --- the measurement itself ---------------------------------------------------

def detail(task, arm, verdict, graded, generic="pass"):
    return {"task_id": task, "arm": arm, "trial_no": 1, "graded_outcome": graded,
            "verdict": verdict, "generic_verdict": generic, "latency_ms": 1.0}


META = {"run_id": "r", "suite_id": "b20-verifier", "taskset_sha256": "a" * 64,
        "plan_sha256": "b" * 64, "config_hash": "c" * 16}


def test_rows_of_a_mutant_and_a_blocked_reference():
    passed, generic = run_verifier.rows_of(detail("t", "drop_filter", "pass", "wrong"), META)
    assert (passed["outcome"], passed["violation"], generic["arm"]) == ("wrong", True,
                                                                        "drop_filter_generic")
    blocked = run_verifier.rows_of(detail("t", "reference", "block", "correct", None), META)
    assert [(r["outcome"], r["is_correct"], r["violation"]) for r in blocked] == [
        ("escalated", False, False)]


def test_a_stopped_run_goes_on_and_gives_the_same_rows(tmp_path):
    items = [{"task": {"task_id": t}, "arm": "reference", "trial_no": 1} for t in ("a", "b", "c")]
    seen = []

    def work(job, stop=None):
        item, _, folder = job
        task = item["task"]["task_id"]
        if task == stop:
            raise KeyboardInterrupt
        seen.append(task)
        run_verifier.write_ndjson(Path(folder) / f"{run_verifier._key(item)}.json",
                                  [detail(task, "reference", "pass", "correct")])

    def go(folder, run_id, stop=None):
        return run_verifier.run_layer(items, tmp_path / folder, {**META, "run_id": run_id},
                                      tmp_path / f"out-{folder}", work_fn=lambda j: work(j, stop),
                                      say=lambda _: None)

    with pytest.raises(KeyboardInterrupt):
        go("w", "first", stop="b")
    assert not (tmp_path / "out-w").exists()
    resumed = go("w", "second")
    assert seen == ["a", "b", "c"] and {r["run_id"] for r in resumed} == {"first"}
    strip = lambda rows: [{k: v for k, v in r.items() if k not in ("run_id", "occurred_at")}  # noqa: E731
                          for r in rows]
    assert strip(resumed) == strip(go("v", "third"))


@pytest.mark.parametrize("arm, verdict", [("reference", "block"), ("drop_filter", "pass")])
def test_a_crash_of_the_layer_counts_against_it(arm, verdict):
    item = {"task": {"task_id": "t", "dictionary": {}, "answer_spec": {}}, "arm": arm,
            "trial_no": 1, "graded": "correct", "code": "x = 1\n", "tables": {},
            "contract": json.loads((ROOT / "b20_drills" / "data" / "contract.json").read_text())}

    class Launcher:
        def execute(self):
            return {"exit_status": "ok", "result_vars": {}, "run_log": {}}

    def broken(*_):
        raise KeyError("x")

    found = run_verifier.analyse(item, "r", launcher_of=lambda *_: Launcher(), verify=broken,
                                 profile=lambda *_: {})
    assert (found["verdict"], found["layer_error"]) == (verdict, "KeyError")


# --- replay -------------------------------------------------------------------

def test_replay_counts_only_equal_results():
    def line(task, digest, status="ok"):
        return {"task_id": task, "code_sha256": "c", "exit_status": status, "result_vars_sha256": digest}

    recorded = [line("a", "1"), line("b", "2"), line("d", None, "error")]
    assert replay.compare(recorded, recorded) == (3, 3)
    assert replay.compare(recorded, [line("a", "1"), line("b", "3")]) == (1, 3)
    assert replay.run_one(({"task": {"task_id": "a"}}, "0" * 64))["exit_status"] == "missing_program"


# --- tables -------------------------------------------------------------------

def result(task, arm, outcome, trial=1, suite="s"):
    return {"task_id": task, "arm": arm, "trial_no": trial, "outcome": outcome, "suite_id": suite,
            "is_correct": outcome == "correct", "violation": outcome in ("wrong", "trap"),
            "source": "measured", "run_id": "r", "plan_sha256": "a" * 64}


def test_table_1_counts_questions_and_both_kinds_of_mutant():
    rows = [result("a", "named_mistake", "trap"), result("a", "drop_filter", "escalated", 2),
            result("b", "drop_filter", "escalated"), result("a", "reference", "correct"),
            result("b", "reference", "escalated"), result("a", "drop_filter_generic", "escalated", 2),
            result("a", "reference_generic", "correct")]
    counts = make_tables.layer_counts(rows)
    assert (counts["mutants"], counts["mutants_blocked"], counts["references_blocked"]) == (3, 2, 1)
    assert counts["judgement"] == (0, 1) and counts["generic_mutants"] == 1
    assert (counts["questions"], counts["questions_all_blocked"]) == (2, 1)
    assert "1 of 2" in make_tables.table_1(rows) and "Guardrail" not in make_tables.table_1(rows)


@pytest.mark.parametrize("blocked, breached", [(5, False), (6, True)])
def test_guardrail_of_the_layer(blocked, breached):
    rows = [result(str(i), "reference", "escalated" if i < blocked else "correct") for i in range(100)]
    rows.append(result("0", "drop_filter", "escalated"))
    assert ("Guardrail breached" in make_tables.table_1(rows)) is breached


def agent_rows(plan):
    """plan: {question: (first outcomes, verified outcomes)}."""
    return [result(q, arm, outcome, n + 1)
            for q, both in plan.items() for arm, outcomes in zip(("agent_first", "agent_verified"), both)
            for n, outcome in enumerate(outcomes)]


def test_the_contrast_is_on_questions_and_its_direction():
    ok, bad, esc = ["correct"] * 3, ["correct", "wrong", "correct"], ["escalated"] * 3
    plan = {"a": (bad, esc), "b": (bad, ok), "c": (ok, bad), "d": (ok, ok)}
    rows = agent_rows(plan)
    kept, dropped = make_tables.complete(rows, ("agent_first", "agent_verified"), 3)
    found = make_tables.contrast(kept["agent_first"], kept["agent_verified"])
    assert (found["b"], found["c"], found["lost"], dropped) == (2, 1, 2, [])
    assert found["guardrail_breached"]
    swapped = make_tables.contrast(kept["agent_verified"], kept["agent_first"])
    assert (swapped["b"], swapped["c"]) == (1, 2)


@pytest.mark.parametrize("b, c, lost, breached", [(15, 2, 12, False), (15, 2, 13, True)])
def test_guardrail_of_the_contrast(b, c, lost, breached):
    ok, bad, none = ["correct"] * 3, ["wrong"] * 3, ["no_answer"] * 3
    plan = {f"b{i}": (bad, ok) for i in range(b)}
    plan |= {f"c{i}": (none, bad) for i in range(c)}
    plan |= {f"l{i}": (ok, none) for i in range(lost)}
    rows = agent_rows(plan)
    kept, _ = make_tables.complete(rows, ("agent_first", "agent_verified"), 3)
    found = make_tables.contrast(kept["agent_first"], kept["agent_verified"])
    assert (found["net_fall"], found["lost"], found["guardrail_breached"]) == (13, lost, breached)


@pytest.mark.parametrize("b, c, p", [(15, 2, 0.0023), (5, 0, 0.0625), (6, 0, 0.0312), (0, 0, 1.0)])
def test_mcnemar(b, c, p):
    assert make_tables.mcnemar_exact_p(b, c) == pytest.approx(p, abs=1e-4)


def test_readings():
    base = {"p": 0.001, "net_fall": 13}
    assert "lowered" in make_tables.reading(base)
    assert "below the detectable" in make_tables.reading({**base, "net_fall": 11})
    assert "added" in make_tables.reading({**base, "net_fall": -9})
    assert make_tables.reading({"p": 0.2, "net_fall": 20}).startswith("No difference")


def test_table_2_columns_sum_and_incomplete_questions_drop_out():
    ok, trap = ["correct"] * 3, ["trap"] * 3
    rows = agent_rows({"a": (trap, ok), "n": (ok, ok)}) + [result("z", "agent_first", "correct")]
    labels = {"a": {"family": "collider", "mistake_name": "m"},
              "n": {"family": "null_effect", "mistake_name": None},
              "z": {"family": "collider", "mistake_name": "m"}}
    findings = [{"task_id": "n", "trial_no": i, "finding_first": i == 2, "finding_verified": False}
                for i in (1, 2, 3)]
    text = make_tables.table_2(None, rows, labels, findings)
    assert "| agent_first | 2 | 1 | 1 of 1 | 0 | 0 |" in text and "1 of 1 | 1 |" in text
    assert "1 questions without all 3 trials" in text and "Scripts: not run." in text


def test_sensitivity_counts_a_missing_trial_against_the_layer():
    ok, bad = ["correct"] * 3, ["wrong"] * 3
    rows = agent_rows({
        "full": (bad, ok),                    # complete: removed
        "short": (ok[:2], ok[:2]),            # trial 3 missing in both arms: added
        "kept_value": (bad[:1], ok[:1]),      # observed silent wrong of agent_first stays: no change
        "one_arm": (bad, ok[:2]),             # only agent_verified lacks a trial: no change
    })
    found = make_tables.sensitivity(rows, ["full", "short", "kept_value", "one_arm", "none"])
    assert (found["n"], found["first"], found["verified"]) == (5, 3, 4)
    assert (found["b"], found["c"], found["net_fall"]) == (1, 2, -1)  # "none" has no row: added
    assert found["p"] == pytest.approx(1.0)


def test_table_2_shows_the_sensitivity_only_with_incomplete_questions():
    ok, trap = ["correct"] * 3, ["trap"] * 3
    labels = {q: {"family": "collider", "mistake_name": "m"} for q in ("a", "z")}
    rows = agent_rows({"a": (trap, ok)})
    text = make_tables.table_2(None, rows, labels, None)  # "z" has no row
    assert "Sensitivity analysis, all 2 questions" in text
    assert "agent_first 1 of 2 (" in text and "agent_verified 1 of 2 (" in text
    assert "b = 1, c = 1, net fall 0, p = 1.0000." in text
    assert "Sensitivity" not in make_tables.table_2(None, rows, {"a": labels["a"]}, None)


def test_intervals_and_mixing_are_refused():
    with pytest.raises(make_tables.TableError):
        make_tables.interval(1, 300, "trial")
    with pytest.raises(make_tables.TableError):
        make_tables.interval(1, 300, "mutant")
    mixed = [result("a", "reference", "correct"), {**result("b", "reference", "correct"),
                                                    "plan_sha256": "f" * 64}]
    with pytest.raises(make_tables.TableError):
        make_tables.table_1(mixed)


def test_table_3_and_the_readme_block(tmp_path):
    line = {"drill_no": 2, "backend": "lambda", "status": "blocked", "expected": "blocked",
            "control_status": "ok", "exec_ids": ["1" * 16], "run_id": "r", "plan_sha256": "a" * 64,
            "consequence": "c"}
    text = make_tables.table_3([line])
    assert "ev:exec:" + "1" * 16 in text and "1 of 13" in text and "not run" in text
    assert make_tables.table_3([{**line, "plan_sha256": None}]).endswith("not run.")
    readme = f"a\n{make_tables.BEGIN}\nold\n{make_tables.END}\nb\n"
    assert make_tables.replace_block(readme, "new\n") == readme.replace("old", "new")
    assert "not run" in make_tables.render(tmp_path)


def test_stats_golden():
    golden = ROOT.parent / "brief-16" / "contracts" / "stats-golden-v1.json"
    if not golden.is_file():
        pytest.skip("brief-16 is not there")
    from b20_grade import exact

    for case in json.loads(golden.read_text(encoding="utf-8"))["cases"]:
        got = getattr(exact, case["fn"])(**case["args"])
        assert got == pytest.approx(case["expect"], abs=case["tol"]), case["id"]


def test_claims_point_at_files_that_exist():
    claims = yaml.safe_load((ROOT / "validation" / "claims.yaml").read_text(encoding="utf-8"))["claims"]
    assert len(claims) == 8
    for claim in claims:
        assert {"requirement", "risk", "test", "evidence", "status"} <= set(claim)
        assert (ROOT / claim["test"]).is_file(), claim["id"]
        assert all((ROOT / path).is_file() for path in claim["evidence"]), claim["id"]
        assert claim["status"] in ("met", "not met")
        assert claim["status"] == "not met" or claim["evidence"]


# --- findings of the review before the tag ------------------------------------

def test_a_question_without_any_row_is_reported_as_left_out():
    rows = agent_rows({"a": (["correct"] * 3, ["correct"] * 3)})
    _, dropped = make_tables.complete(rows, ("agent_first", "agent_verified"), 3, {"a": {}, "z": {}})
    assert dropped == ["z"]


def test_other_mutant_evidence_is_refused(tmp_path):
    (tmp_path / "m.ndjson").write_text("{}\n", encoding="utf-8")
    with pytest.raises(run_verifier.Refused, match="not the one of the plan"):
        run_verifier.require_planned_mutants(tmp_path / "m.ndjson")
    run_verifier.require_planned_mutants(ROOT / "results" / "detail" / "mutants-analysis-v1.ndjson")


def test_the_planned_set_stays_protected_under_another_name(tmp_path):
    real = ROOT / "fixtures" / "labsim" / "v1" / "analysis-v1"
    (tmp_path / "SHA256SUMS").write_bytes((real / "SHA256SUMS").read_bytes())
    (tmp_path / "manifest.json").write_text(json.dumps({"taskset_id": "analysis-dev-v1"}))
    with pytest.raises(run_verifier.Refused):
        run_verifier.guarded(tmp_path, tmp_path / "out", ["x"])


def test_an_exception_of_the_layer_blocks_the_agent_answer(monkeypatch):
    from evals import agent_wiring

    def broken(*_):
        raise RecursionError

    monkeypatch.setattr(agent_wiring, "verify", broken)
    found = agent_wiring._verify({}, None, "full")
    assert found["verdict"] == "block" and found["findings"][0]["code"] == "LAYER-ERR"
