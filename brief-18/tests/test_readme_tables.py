"""README, claims and talk against the files they come from."""

import json
import re
import shutil
from pathlib import Path

import pytest
import yaml

from tools import readme_tables as tables

BRIEF = Path(__file__).resolve().parents[1]
README = (BRIEF / "README.md").read_text(encoding="utf-8")
SECTIONS = ["Problem", "Decision", "Metric and plan before the score", "Baseline", "Counts with intervals", "Cost",
            "Failures and open checks", "What it does not show", "One run command", "AI assistance"]
FORBIDDEN = re.compile(r"\b(compliant|validated|pre-registered|proves?|proven|traffic|users|production)\b", re.I)


def chosen(m, k, upper):
    return {"cutoff": 1.2, "m": m, "k": k, "upper": upper}


def certificate(certified=True, llm=True):
    steps = [{"cutoff": 1.2, "m": 600, "k": 40 if certified else 90, "p": 0.003, "accepted": certified,
              "upper": 0.0861, "tested": True},
             {"cutoff": 0.9, "m": 700, "k": 90, "p": None, "accepted": False, "upper": 0.15, "tested": False}]
    pick = chosen(600, 40, 0.0861) if certified else None
    draw = {"arm": "random_deferral", "m": 600, "k": 88, "low": 0.12, "high": 0.18, "mean_k": 90.0, "low_k": 80,
            "high_k": 99}
    model = {"leg": "model", "status": "certificate", "n_tasks": 800, "steps": steps, "chosen": pick,
             "naive": chosen(700, 65, 0.11),
             "automate_all": {"arm": "model", "m": 800, "k": 120, "low": 0.12, "high": 0.18},
             "baselines": [{"arm": arm, "m": 800, "k": 300, "low": 0.3, "high": 0.4} for arm in ("rules", "majority")],
             "random_deferral": draw if certified else None}
    leg = made_up_llm_leg()
    return {"source": "measured", "x": 0.1, "delta": 0.05, "policy_sha256": "a" * 64, "plan_sha256": "b" * 64,
            "legs": [model, leg] if llm else [model]}


def made_up_llm_leg():
    """The real function on 200 + 200 tasks: every sample names one class, every fifth task is wrong."""
    from b18_certify.llm import llm_leg

    tasks = {f"t{i:03}": "calibration" if i < 200 else "test" for i in range(400)}
    labels = {t: {"task_id": t, "label_observed": "queue_lag" if i % 5 == 0 else "memory_leak", "ambiguous": False}
              for i, t in enumerate(tasks)}
    base = {"taskset_sha256": "d" * 64, "artefact_sha256": None, "config_hash": "c", "run_id": "r"}
    rows = [base | {"task_id": t, "split": split, "arm": arm, "model_id": arm, "trial_no": trial, "pred": "memory_leak"}
            for t, split in tasks.items() for arm, trials in (("llm", 4), ("rules", 1)) for trial in range(1, trials + 1)]
    return llm_leg(rows, labels, tasks, rows)


def holdout():
    from holdout.score import policy_block

    return {"source": "measured", "n_tasks": 1000, "policy_sha256": "a" * 64,
            "policy": policy_block(True, 0.1, 0.05, 750, 55),
            "model": {"n": 1000, "correct": 850, "interval": interval(850, 1000), "error_rule": "correct when equal"}}


def interval(k, n):
    from b18_certify.stats import cp_interval

    return [round(value, 6) for value in cp_interval(k, n)]


def put(root, path, value):
    (root / path).parent.mkdir(parents=True, exist_ok=True)
    (root / path).write_text(json.dumps(value), encoding="utf-8")


def test_readme_is_what_the_tool_writes():
    assert tables.fill(README, BRIEF) == README
    assert tables.fill(README.replace("|0.85, 0.85|800|", "|0.86, 0.85|800|", 1), BRIEF) == README


def test_missing_results_say_not_run(tmp_path):
    shutil.copytree(BRIEF / "validation", tmp_path / "validation")
    for name in set(tables.TABLES) - {"chart", "acceptance", "cost"}:
        assert tables.TABLES[name](tmp_path).startswith("**Not run.**"), name
    assert tables.cost(tmp_path).count("not run") == 5


def test_a_block_may_not_disappear():
    with pytest.raises(ValueError, match="blocks"):
        tables.fill(README.replace("<!-- BEGIN table:drill -->", ""), BRIEF)


def test_certificate_table(tmp_path):
    put(tmp_path, tables.CERTIFICATE, certificate())
    text = tables.certificate(tmp_path)
    assert "|1.200000|600 of 800|40 of 600|0.0861|not run|1.200000: 65 of 700|" in text
    assert f"|Nova Lite (description)|200|0.10, 0.05|{tables.NOTHING}|0 of 200|" in text
    put(tmp_path, tables.HOLDOUT, holdout())
    assert "|55 of 750 (0." in tables.certificate(tmp_path)
    assert "does not contradict" in tables.holdout(tmp_path)
    put(tmp_path, tables.HOLDOUT, holdout() | {"policy_sha256": "c" * 64})
    with pytest.raises(ValueError, match="different policies"):
        tables.certificate(tmp_path)


def test_nothing_certified_is_printed(tmp_path):
    put(tmp_path, tables.CERTIFICATE, certificate(certified=False, llm=False))
    text = tables.certificate(tmp_path)
    assert f"|model|800|0.10, 0.05|{tables.NOTHING}|0 of 800|none|none|" in text
    assert "|failed, stop|" in tables.steps(tmp_path) and "|not tested|" in tables.steps(tmp_path)
    assert "|policy|0 of 800|" in tables.baseline(tmp_path)
    assert tables.llm(tmp_path).startswith("**Not run.**")


def test_other_tables(tmp_path):
    put(tmp_path, tables.CERTIFICATE, certificate())
    assert "80 and 99 (exact, hypergeometric)" in tables.baseline(tmp_path)
    text = tables.llm(tmp_path)
    assert "**Description.**" in text and tables.NOTHING in text
    assert "|calibration|at least 3|200 of 200|40 of 200|" in text and "|test|at least 0|200 of 200|" in text
    assert text.count("`rules` 40 of 200 (") == 2 and "0 of 800" in text

    from b18_certify.stats import cp_bound
    from ops.replay import summary

    rows = [{"kind": kind, "alarm_seq": 620 if kind == "drill" else None, "automated_after_alarm": 7,
             "delay_audits": 30 + i if kind == "drill" else None, "equals_offline": True, "recount_equal": True,
             "automated_late": 0, "certified_policy": True} for kind in ("drill", "control") for i in range(20)]
    data = {"summary": summary(rows, 40, cp_bound), "offline_summary": summary(rows, 40, cp_bound), "streams": rows}
    put(tmp_path, tables.DRILL, data)
    text = tables.drill(tmp_path)
    assert "|20 of 20 (0.8609)|0|0 of 20 (0.1391)|39.5 (30 to 49), 20 streams|140 (at most 7 in one stream)|" in text
    assert "offline ones: 40 of 40" in text and "uncertified" not in text
    data["streams"] = [row | {"certified_policy": False} for row in rows]
    put(tmp_path, tables.DRILL, data)
    assert "uncertified policy" in tables.drill(tmp_path)


def test_footer_is_the_one_of_the_brief():
    brief = (BRIEF / "BRIEF.md").read_text(encoding="utf-8")
    footer = re.search(r'Footer: "(.+)"', brief).group(1)
    assert f"\n{footer}\n" in README


def test_sections_in_order():
    assert re.findall(r"^## \d+\. (.+)$", README, re.M) == SECTIONS


@pytest.mark.parametrize("name", ["README.md", "TALK.md", "DECISIONS.md", "validation/claims.yaml",
                                  "docs/adr/0001-selective-risk-not-conformal-sets.md"])
def test_words(name):
    text = (BRIEF / name).read_text(encoding="utf-8")
    assert not FORBIDDEN.findall(text)
    assert not re.search(r"\d\s?%(?! of the draws)", re.sub(r"95%", "", text)), "a bare percentage"
    assert "\r" not in text


def test_the_word_check_finds_a_word():
    assert FORBIDDEN.findall("the pack is validated") and not FORBIDDEN.findall("a validation-style pack")


def test_claims():
    claims = yaml.safe_load((BRIEF / "validation" / "claims.yaml").read_text(encoding="utf-8"))["claims"]
    assert [claim["id"] for claim in claims] == [f"B18-C{i}" for i in range(1, 9)]
    for claim in claims:
        assert all(claim[field] for field in ("requirement", "risk", "test", "evidence"))
        assert claim["status"] in ("met", "not met")
        assert (claim["status"] == "met") == (not claim["open"])
        missing = [path for path in claim["evidence"] if not (BRIEF / path).exists()]
        assert claim["status"] == "not met" or not missing, (claim["id"], missing)


def test_talk():
    text = (BRIEF / "TALK.md").read_text(encoding="utf-8")
    abstract = text.split("## Abstract")[1].split("##")[0].split()
    assert len(abstract) <= 100
    figures = text.split("## Three figures")[1].split("##")[0]
    assert len(re.findall(r"^\d\. ", figures, re.M)) == 3
    assert all(f"**{field}:**" in text for field in ("Title", "Venue", "Deadline"))
