"""The probe handler of p5-lambda-package: offline, no AWS."""

import json
import re
import sys
from pathlib import Path

import pytest
import yaml

BRIEF = Path(__file__).resolve().parent.parent

if sys.platform == "win32":
    pytest.skip("the handler reads ru_maxrss: Linux only", allow_module_level=True)

sys.path.insert(0, str(BRIEF / "tools"))
import probe_handler  # noqa: E402

GOOD = {"tests": 720, "peak_rss_mb": 768, "import_seconds": 1.0, "compute_seconds": 149.0}


def item():
    tests = yaml.safe_load((BRIEF / "probe.yaml").read_text(encoding="utf-8"))["tests"]
    return next(t for t in tests if t["id"] == "p5-lambda-package")


def test_probe_item_names_this_handler_and_its_limits():
    test = item()
    create = test["steps"][0]["parameters"]
    assert create["Handler"] == "probe_handler.lambda_handler"
    assert create["Code"]["S3Key"] == "probe/19-monitor/probe.zip"
    assert create["Timeout"] > probe_handler.MAX_SECONDS
    assert create["MemorySize"] > probe_handler.MAX_RSS_MB
    numbers = re.findall(r"(\d+) tests, peak RSS at most (\d+) MB, at most (\d+) s", test["go"])
    assert numbers == [(str(probe_handler.EXPECTED_TESTS), str(probe_handler.MAX_RSS_MB),
                        str(probe_handler.MAX_SECONDS))]


def test_handler_runs_the_whole_workload(capsys, monkeypatch):
    # ru_maxrss is the peak of the whole pytest process, not of the handler.
    monkeypatch.setattr(probe_handler, "peak_rss_mb", lambda: 100.0)
    report = probe_handler.lambda_handler({}, None)
    assert report["tests"] == 720
    assert report["compute_seconds"] > 0 and report["peak_rss_mb"] > 0
    assert json.loads(capsys.readouterr().out) == report


def test_same_seed_same_tests():
    rng = probe_handler.np.random.default_rng
    first, second = (probe_handler._batches(rng(probe_handler.SEED), 2) for _ in range(2))
    assert first == second
    assert probe_handler.run(2)["tests"] == 24


def test_ks_matches_scipy():
    from scipy.stats import ks_2samp

    rng = probe_handler.np.random.default_rng(1)
    reference = probe_handler.np.sort(rng.standard_normal(2000))
    values = rng.standard_normal(200) + 0.2
    expected = ks_2samp(values, reference, method="asymp").pvalue
    assert probe_handler._ks_p_value(reference, values) == pytest.approx(expected)


def test_limits_hold_at_their_edge():
    assert probe_handler.missed_limits(GOOD) == []


@pytest.mark.parametrize("change, missed", [
    ({"tests": 719}, "tests"),
    ({"peak_rss_mb": 768.1}, "peak_rss_mb"),
    ({"compute_seconds": 149.1}, "seconds"),
])
def test_a_missed_limit_fails_the_call(monkeypatch, change, missed):
    monkeypatch.setattr(probe_handler, "run", lambda: {**GOOD, **change})
    with pytest.raises(RuntimeError, match=missed):
        probe_handler.lambda_handler({}, None)


def test_handler_needs_neither_aws_nor_the_monitor():
    source = (BRIEF / "tools" / "probe_handler.py").read_text(encoding="utf-8")
    assert not re.search(r"^\s*(?:import|from)\s+(?:boto3|botocore|b19_)", source, re.MULTILINE)
