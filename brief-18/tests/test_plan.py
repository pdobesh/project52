"""The analysis plan: complete, hashed the same way everywhere, equal to the constants in the code."""
import hashlib
import importlib.util
from pathlib import Path

import pytest

from b18_audit import streams
from b18_audit.cusum import Cusum
from b18_certify import procedure, report, run, score
from b18_certify.stats import binom_cdf, cp_bound
from plan import planfile

ROOT = Path(__file__).resolve().parents[1]
TEXT = planfile.PLAN_PATH.read_text(encoding="utf-8")
PLAN = planfile.parse(TEXT)
HASH = planfile.plan_sha256(PLAN)

# The only fields that may wait for another brief or the owner until the tag.
MAY_WAIT = {
    "tasksets.main.taskset_sha256",
    "tasksets.main.holdout_labels_sha256",
    "tasksets.llm.taskset_sha256",
    "tasksets.golden_ids.sha256",
    "llm.owner_approval",
    "smoke.owner_approval",
    "drill.replay.owner_approval",
}
SECTIONS = {
    "schema", "plan_id", "brief", "synthetic", "deviations_file", "question", "estimand", "unit",
    "assumptions", "tasksets", "protected_labels", "artefact", "error", "certificate",
    "detectable_difference", "baselines", "controls", "calibration_report", "llm", "smoke", "call_cap",
    "holdout", "audit", "drill", "randomness", "reporting",
}  # fmt: skip


def test_the_plan_has_every_section_and_no_other():
    assert set(PLAN) == SECTIONS


def test_only_the_known_fields_are_open():
    assert set(planfile.unfilled(PLAN)) <= MAY_WAIT
    assert planfile.unfilled({"a": {"b": ""}, "c": [None, 0, False]}) == ["a.b", "c[0]"]


def test_the_committed_hash_is_the_hash_of_the_plan():
    assert planfile.HASH_PATH.read_text(encoding="utf-8").strip() == HASH
    changed = planfile.parse(TEXT.replace("  delta: 0.05", "  delta: 0.06"))
    assert planfile.plan_sha256(changed) != HASH


def test_canonical_form():
    # The expected hash was computed outside Python, with sha256sum.
    plan = planfile.parse('b: ["x", 6]\na: 0.10\n')
    assert planfile.canonical(plan) == b"a: 0.1\nb:\n- x\n- 6\n"
    assert planfile.plan_sha256(plan) == (
        "31b449d124a37e692c1c60b43c3554a1357b2b05f8a7a870ed65e2e39ff8f32a"
    )
    assert planfile.plan_sha256(planfile.parse("b: [x, 7]\na: 0.10\n")) != planfile.plan_sha256(plan)


def test_layout_does_not_count_but_order_in_a_list_does():
    assert planfile.plan_sha256(planfile.parse("# note\n" + TEXT.replace("\n", "\r\n"))) == HASH
    assert planfile.plan_sha256(dict(reversed(PLAN.items()))) == HASH
    swapped = TEXT.replace("[0.20, 0.35,", "[0.35, 0.20,")
    assert swapped != TEXT and planfile.plan_sha256(planfile.parse(swapped)) != HASH


def test_the_same_canonical_form_as_brief_16():
    path = ROOT.parent / "brief-16" / "plan" / "planfile.py"
    if not path.is_file():
        pytest.skip("brief-16/plan/planfile.py is not there")
    spec = importlib.util.spec_from_file_location("b16_planfile", path)
    other = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(other)
    assert other.canonical(PLAN) == planfile.canonical(PLAN)


@pytest.mark.parametrize(
    "text",
    [
        "a: 1\na: 2\n",
        "a: {b: 1, b: 2}\n",
        "a: &x [1]\nb: *x\n",
        "a: 2026-12-24\n",
        "a: .nan\n",
        "1: a\n",
        "- a\n",
        "x_sha256: " + "1" * 64 + "\n",
        "config_hash: " + "1" * 64 + "\n",
    ],
)
def test_the_loader_refuses_what_makes_the_hash_ambiguous(text):
    with pytest.raises(ValueError):
        planfile.parse(text)


def test_the_loader_takes_a_quoted_hash():
    assert planfile.parse(f'x_sha256: "{"1" * 64}"\n') == {"x_sha256": "1" * 64}


def test_constants_in_the_code_are_those_of_the_plan():
    cert = PLAN["certificate"]
    assert tuple(cert["cutoffs"]["target_shares"]) == score.TARGETS
    assert tuple(PLAN["llm"]["cutoffs"]) == score.LLM_CUTOFFS
    assert PLAN["llm"]["samples_per_task"] == score.LLM_TRIALS
    result = procedure.certify({"t": 1.0}, {"t": False}, [1.0])
    assert (result["x"], result["delta"]) == (cert["x"], cert["delta"])
    chart = Cusum()
    audit = PLAN["audit"]
    assert (chart.p0, chart.p1, chart.h) == (audit["p_in_control"], audit["p_tuned"], audit["limit"])
    assert round(chart.step_wrong, 6) == audit["step_wrong"]
    assert round(chart.step_right, 6) == audit["step_right"]


def test_constants_of_drill_report_and_baseline():
    drill, seeds, rep = PLAN["drill"], PLAN["randomness"], PLAN["calibration_report"]
    assert drill["streams"] == {"drill": streams.STREAMS_PER_KIND, "control": streams.STREAMS_PER_KIND}
    assert drill["swap_after"] == streams.SWAP_AFTER
    assert PLAN["audit"]["share"] == streams.AUDIT_SHARE
    assert seeds["root_seed"] == streams.ROOT_SEED == report.ROOT_SEED == run.ROOT_SEED
    assert (seeds["family"], seeds["taskset_id"]) == (streams.FAMILY, streams.TASKSET_ID)
    assert (rep["bins"], rep["brier_bootstrap_resamples"]) == (report.N_BINS, report.RESAMPLES)


def test_replay_settings_are_those_of_the_script():
    from ops import replay

    plan = PLAN["drill"]["replay"]
    assert (plan["batch_size"], plan["seconds_per_batch"]) == (replay.BATCH, replay.PACE_S)
    assert plan["tasks_per_second"] == replay.BATCH / replay.PACE_S
    assert plan["wait_after_reset_s"] == replay.CACHE_WAIT_S
    assert plan["opening_seq_no"] == streams.OPENING_SEQ


def test_the_certificate_run_accepts_the_plan():
    assert run.read_plan(planfile.PLAN_PATH, "sim") == HASH


def test_llm_settings_are_those_of_evals():
    from b18_live import complete, request

    config, llm = request.load_config(), PLAN["llm"]
    assert config["request"] == {
        "model_id": llm["model_id"],
        "region": llm["region"],
        "inference": {"maxTokens": llm["max_tokens"], "temperature": llm["temperature"]},
    }
    assert config["samples_per_task"] == llm["samples_per_task"]
    assert (llm["prompt_sha256"], llm["config_hash"]) == (request.prompt_sha256(), request.config_hash(config))
    smoke = PLAN["smoke"]
    assert smoke["min_readable"] == complete.SMOKE_MIN_READABLE
    assert smoke["samples"] == sum(config["suites"]["smoke"]["splits"].values()) * llm["samples_per_task"]
    assert config["suites"]["llm-samples"]["splits"] == llm["splits"]
    assert list(config["suites"]["smoke"]["splits"]) == [PLAN["smoke"]["split"]]


def test_ranks_of_the_cutoffs():
    cutoffs = PLAN["certificate"]["cutoffs"]
    # Scores 200, 199, ... 1: the cut-off at rank r is 201 - r.
    picked = score.pick_cutoffs(range(1, 201), cutoffs["target_shares"])
    assert [201 - value for value in picked] == cutoffs["ranks_of_200"]


def _rate(share_accepted, low, high):
    """The error rate at which share_accepted, falling in the rate, reaches the planned power."""
    for _ in range(50):
        middle = (low + high) / 2
        low, high = (middle, high) if share_accepted(middle) > 0 else (low, middle)
    return round(low, 3)


def test_detectable_differences():
    plan, x = PLAN["detectable_difference"], PLAN["certificate"]["x"]
    delta, power = PLAN["certificate"]["delta"], plan["power"]
    cert = plan["certificate_x_0_10"]
    for m, k, rate in zip(cert["m"], cert["max_errors"], cert["true_error_rate"], strict=True):
        assert binom_cdf(k, m, x) <= delta < binom_cdf(k + 1, m, x)
        assert _rate(lambda p, k=k, m=m: binom_cdf(k, m, p) - power, 0.0, x) == rate
    hold = plan["holdout_contradiction"]
    for m, k, rate in zip(hold["m"], hold["min_errors"], hold["true_error_rate"], strict=True):
        assert cp_bound(k - 1, m, 0.95, "lower") <= x < cp_bound(k, m, 0.95, "lower")
        assert _rate(lambda p, k=k, m=m: binom_cdf(k - 1, m, p) - (1 - power), x, 0.5) == rate
    drill = plan["drill_20_streams"]
    lower = [round(cp_bound(k, 20, 0.95, "lower"), 3) for k in drill["alarms"]]
    upper = [round(cp_bound(k, 20, 0.95, "upper"), 3) for k in drill["false_alarms"]]
    assert (lower, upper) == (drill["lower_bound"], drill["upper_bound"])


def test_call_cap_adds_up():
    llm, cap = PLAN["llm"], PLAN["call_cap"]
    assert sum(llm["splits"].values()) * llm["samples_per_task"] == cap["planned"] == 1600
    assert cap["smoke"] == PLAN["smoke"]["max_calls"] == 150
    assert cap["planned"] + cap["smoke"] <= cap["brief_total"] == 2000


LIVE = ({"prompt_sha256": "b" * 64, "config_hash": "c" * 64}, [])


def _ready(tmp_path):
    """A made-up tree in which every open field of the plan is filled and correct."""
    plan = planfile.parse(TEXT)
    for name, key in (("main", "triage-v1"), ("llm", "triage-llm-v1")):
        folder = tmp_path / key
        folder.mkdir()
        (folder / "SHA256SUMS").write_bytes(key.encode())
        plan["tasksets"][name]["path"] = key
        plan["tasksets"][name]["taskset_sha256"] = hashlib.sha256(key.encode()).hexdigest()
    plan["tasksets"]["main"]["holdout_labels_sha256"] = "a" * 64
    manifest = tmp_path / "triage-v1" / "manifest.json"
    manifest.write_text('{"holdout_labels_sha256": "%s"}' % ("a" * 64), encoding="utf-8")
    ids = "".join(f"{number:016x}\n" for number in range(200)).encode()
    (tmp_path / "golden.txt").write_bytes(ids)
    plan["tasksets"]["golden_ids"] |= {"path": "golden.txt", "sha256": hashlib.sha256(ids).hexdigest()}
    plan["llm"] |= {"prompt_sha256": "b" * 64, "config_hash": "c" * 64}
    plan["llm"]["owner_approval"] = plan["smoke"]["owner_approval"] = "2027-01-01"
    plan["drill"]["replay"]["owner_approval"] = "2027-01-01"
    return plan


def test_check_passes_only_when_the_plan_is_ready(tmp_path):
    plan = _ready(tmp_path)
    assert planfile.problems(plan, tmp_path, LIVE) == []
    (tmp_path / "triage-v1" / "SHA256SUMS").write_bytes(b"other")
    (tmp_path / "golden.txt").write_bytes(b"0\n0\n")
    plan["llm"]["prompt_sha256"] = "short"
    plan["llm"]["config_hash"] = "TO_FILL"
    live = (LIVE[0], ["request.inference.temperature"])
    assert planfile.problems(plan, tmp_path, live) == [
        "unfilled field: llm.config_hash",
        "llm.prompt_sha256 is not a SHA-256",
        "llm.prompt_sha256 differs from evals/",
        "llm.config_hash differs from evals/",
        "waits for the owner in evals/: request.inference.temperature",
        "tasksets.main: sha256 differs from SHA256SUMS",
        "tasksets.golden_ids: sha256 differs from the file",
        "tasksets.golden_ids: wrong number of IDs",
    ]


def test_the_deviations_table_is_outside_the_hash():
    table = ROOT / PLAN["deviations_file"]
    header = [line for line in table.read_text(encoding="utf-8").splitlines() if line.startswith("|")]
    assert header[0].count("|") == 12 and "Approved by" in header[0]
    assert b"Approved by" not in planfile.canonical(PLAN)
