"""README blocks. The calibration numbers below are made up for the test, they are not results."""

import json
import re
import shutil

import pytest

from b19_score import claims_check, planfile, readme_blocks as rb


@pytest.fixture()
def root(tmp_path):
    for name in (rb.METHOD_TABLES, rb.STREAM_V1 + "/manifest.json", rb.STREAM_V1 + "/dgp.yaml",
                 planfile.PLAN_REL, claims_check.CLAIMS, "README.md"):
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(rb.ROOT / name, tmp_path / name)
    return tmp_path


def add_calibration(root):
    thresholds = {"n_batches": 1800, "n_streams": 30, "target_count": 5, "monitors": {
        "data-drift": {"test_limit": 1.5, "cusum_limit": 2.5, "cusum_k": 0.5},
        "prediction-drift": {"test_limit": 3.5},
        "accuracy": {"cusum_limit": 4.5, "p0": 0.2, "p1": 0.3}}}
    (root / rb.THRESHOLDS).write_bytes(json.dumps(thresholds).encode())
    one = {"alarms": 5, "streams_with_alarm": 4, "selection": "plateau", "edge": False}
    report = {"thresholds_sha256": planfile.file_sha256(root / rb.THRESHOLDS), "configs_tried": 3,
              "monitors": {m: one for m in rb.MONITORS}}
    (root / rb.CALIBRATION).write_bytes(json.dumps(report).encode())


def test_write_then_check(root):
    assert rb.main(["write"], root) == 0
    assert rb.main(["check"], root) == 0
    assert b"\r" not in (root / "README.md").read_bytes()


def test_changed_number_fails(root):
    rb.main(["write"], root)
    path = root / "README.md"
    text = path.read_text(encoding="utf-8")
    assert "996 of 20,000" in text
    path.write_bytes(text.replace("996 of 20,000", "995 of 20,000").encode())
    assert rb.differing(path.read_text(encoding="utf-8"), rb.build(root)) == ["method2"]
    assert rb.main(["check"], root) == 1


def test_calibration_appears_later(root):
    rb.main(["write"], root)
    assert rb.NOT_YET in rb.build(root)["calibration"]
    add_calibration(root)
    assert rb.main(["check"], root) == 1
    assert rb.main(["write"], root) == 0
    text = (root / "README.md").read_text(encoding="utf-8")
    assert "5 of 1,800 (0." in text and "4 of 30 (" in text
    assert "Number of configurations tried: 3." in text


def test_plan_block_states_what_is_fixed_before_a_run(root):
    text = rb.build(root)["plan"]
    assert "Stopping rule:" in text and "call cap 0" in text
    assert "18 of 20 excludes a detection probability below 0.717" in text


def test_claims_block_follows_the_claims(root):
    rb.main(["write"], root)
    path = root / claims_check.CLAIMS
    path.write_bytes(path.read_bytes().replace(b"status: not met", b"status: met", 1))
    assert rb.differing((root / "README.md").read_text(encoding="utf-8"), rb.build(root)) == ["claims"]
    path.unlink()
    assert rb.NOT_YET in rb.build(root)["claims"]


def _read(name):
    return (rb.ROOT / name).read_text(encoding="utf-8")


def test_readme_sections_in_the_order_of_the_rules():
    assert re.findall(r"^## (\d+)\. (.+)$", _read("README.md"), re.MULTILINE) == [
        (str(n), title) for n, title in enumerate((
            "Problem", "Decision", "Metric and plan, before the score", "Baseline", "Counts with intervals",
            "Cost", "Failures", "What it does not show", "Run", "AI assistance"), 1)]


def test_footer_is_the_text_of_the_brief():
    footer = re.search(r'Footer: "(.+?)"', _read("BRIEF.md")).group(1)
    assert f"<!-- b19:footer:begin -->\n{footer}\n<!-- b19:footer:end -->" in _read("README.md")


@pytest.mark.parametrize("name", ["README.md", "TALK.md", claims_check.CLAIMS])
def test_no_banned_words(name):
    banned = r"\b(proves?|proven|pre-registered|compliant|validated|traffic|users|production)\b"
    assert re.findall(banned, _read(name), re.IGNORECASE) == []


def test_talk_abstract_has_at_most_100_words():
    abstract = _read("TALK.md").split("**Abstract**")[1].strip().split("\n\n")[0]
    assert 0 < len(abstract.split()) <= 100


def test_one_calibration_file_is_not_measured(root):
    add_calibration(root)
    (root / rb.CALIBRATION).unlink()
    assert rb.NOT_YET in rb.build(root)["calibration"]


def test_calibration_of_other_thresholds_fails(root):
    add_calibration(root)
    (root / rb.THRESHOLDS).write_bytes(b"{}")
    with pytest.raises(rb.BlockError):
        rb.build(root)


def test_missing_inputs(root):
    (root / rb.METHOD_TABLES).unlink()
    (root / rb.STREAM_V1 / "manifest.json").unlink()
    blocks = rb.build(root)
    assert all(rb.NOT_YET in blocks[name] for name in ("set", "method1", "method2"))


def test_scored_results_without_a_table_fail(root):
    path = root / planfile.RESULT_FILES[0]
    path.write_bytes(b"")
    assert rb.main(["check"], root) == 1


@pytest.mark.parametrize("change", [lambda t: t.replace("<!-- b19:set:end -->", ""),
                                    lambda t: t + "<!-- b19:set:begin -->\n"])
def test_broken_markers_fail(root, change):
    path = root / "README.md"
    path.write_bytes(change(path.read_text(encoding="utf-8")).encode())
    assert rb.main(["write"], root) == 1


def test_unknown_command():
    assert rb.main([]) == 2
