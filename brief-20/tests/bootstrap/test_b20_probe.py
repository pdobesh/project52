"""Shape of probe.yaml and of the tool request for the suite b16-probe. Nothing is called."""

import json
import re
from pathlib import Path

import yaml

BRIEF = Path(__file__).resolve().parents[2]
TEXT = (BRIEF / "probe.yaml").read_text(encoding="utf-8")
PROBE = yaml.safe_load(TEXT)


def test_header():
    assert (PROBE["version"], PROBE["brief"]) == (1, "brief-20")
    ids = [t["id"] for t in PROBE["tests"]]
    assert len(ids) == len(set(ids)) and all(i.startswith("b20-") for i in ids)


def test_wave_one_only_reads_and_costs_nothing():
    for test in PROBE["tests"]:
        assert set(test) == {"id", "wave", "writes", "costs", "service", "operation", "parameters", "record",
                             "go", "decides"}, test["id"]
        assert (test["wave"], test["writes"], test["costs"]) == (1, False, False), test["id"]
        assert re.fullmatch(r"(get|list|describe)_[a-z_]+", test["operation"]), test["id"]


def test_no_arn_and_no_account_number():
    assert "arn:" not in TEXT
    assert not re.search(r"(?<!\d)\d{12}(?!\d)", TEXT)


def test_tool_request():
    request = json.loads((BRIEF / "tests" / "fixtures" / "tool-call-request.json").read_text(encoding="utf-8"))
    assert request["toolConfig"]["toolChoice"] == {"auto": {}}
    (tool,) = request["toolConfig"]["tools"]
    assert tool["toolSpec"]["name"] == "submit_answer"
    assert tool["toolSpec"]["inputSchema"]["json"]["required"] == ["answer"]
    assert request["inferenceConfig"] == {"maxTokens": 300, "temperature": 0}
