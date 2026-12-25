"""The site: deterministic, escaped, sources apart, honest about missing results."""

import importlib.util
import json
import re
import shutil
from pathlib import Path

import pytest

from labsim.core import write_ndjson

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("site_build", ROOT / "brief-16" / "site" / "build.py")
site_build = importlib.util.module_from_spec(spec)
spec.loader.exec_module(site_build)

EXAMPLE = json.loads(
    (ROOT / "brief-16/fixtures/contracts/eval-result-v1.example.ndjson").read_text(encoding="utf-8")
)


@pytest.fixture
def root(tmp_path):
    """A repository with the schema only."""
    target = tmp_path / "brief-16" / "contracts"
    target.mkdir(parents=True)
    shutil.copy(ROOT / "brief-16/contracts/eval-result-v1.schema.json", target)
    return tmp_path


def put(root, brief, name, *changes):
    folder = root / f"brief-{brief}" / "results"
    folder.mkdir(parents=True, exist_ok=True)
    write_ndjson(folder / f"{name}.ndjson", [{**EXAMPLE, **change} for change in changes])


def sections(page):
    return dict(re.findall(r'<section id="(\w+)">(.*?)</section>', page, re.S))


def test_empty_repository_says_so(root):
    page = site_build.build(root)
    assert all("No results yet." in part for part in sections(page).values())
    assert "No results yet from: Brief 16, Brief 17, Brief 18, Brief 19, Brief 20." in page
    assert "<table>" not in page


def test_same_input_same_page(root):
    put(root, 17, "b", {"trial_no": 1}, {"trial_no": 2})
    put(root, 17, "a", {"suite_id": "b17-drill"})
    assert site_build.build(root) == site_build.build(root)


def test_input_is_escaped(root):
    evil = "<script>alert(1)</script>"
    put(root, 17, "x", {"arm": evil, "suite_id": evil})
    page = site_build.build(root)
    assert evil not in page and "<script" not in page
    assert "&lt;script&gt;" in page


def test_sources_are_never_pooled(root):
    put(root, 16, "x", {"source": "sim"}, {"source": "measured", "is_correct": False, "outcome": "wrong"})
    parts = sections(site_build.build(root))
    assert "<td>1 of 1</td>" in parts["sim"] and "<td>0 of 1</td>" not in parts["sim"]
    assert "<td>0 of 1</td>" in parts["measured"] and "<td>1 of 1</td>" not in parts["measured"]
    assert "No results yet." in parts["real"]


def test_the_unit_is_the_task(root):
    put(root, 17, "x", *({"trial_no": n} for n in (1, 2, 3)))
    assert "<td>1 of 1</td>" in site_build.build(root)


def test_tuning_shows_no_score(root):
    put(root, 17, "x", {"suite_id": "b17-prompt-dev-01"})
    part = sections(site_build.build(root))["measured"]
    assert "not a score" in part and "<table>" not in part


@pytest.mark.parametrize(
    "change", [{"source": "live"}, {"response": "text"}, {"source": "real"}], ids=["source", "text", "real"]
)
def test_bad_line_stops_the_build(root, change):
    put(root, 17, "x", {})
    assert site_build.build(root)
    put(root, 17, "x", change)
    with pytest.raises(ValueError, match="brief-17/results/x.ndjson"):
        site_build.build(root)


def test_same_trial_twice_stops_the_build(root):
    put(root, 17, "x", {}, {"run_id": "another"})
    with pytest.raises(ValueError, match="twice"):
        site_build.build(root)


def test_every_table_of_results_names_source_and_interval():
    page = site_build.build(ROOT)
    for source, part in sections(page).items():
        for caption in re.findall(r"<caption>(.*?)</caption>", part):
            assert f"Source: {source}." in caption and "Interval" in caption


def test_no_external_resource():
    page = site_build.build(ROOT)
    assert not re.findall(r"""<script|<link|<img|<iframe|\ssrc=|\shref=|url\(|@import""", page)


def test_real_sets_show_the_wrong_method_as_wrong():
    part = sections(site_build.build(ROOT))["real"]
    assert "<td>7 of 15</td>" in part and "WRONG METHOD: pooled trials (wilson_interval)" in part
