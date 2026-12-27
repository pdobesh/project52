"""claims_check: the committed claims pass, planted faults fail."""

import copy
import json

import pytest
import yaml

from b19_score import claims_check


@pytest.fixture
def root(tmp_path):
    """A small brief folder whose claims are all sound."""
    (tmp_path / "validation").mkdir()
    (tmp_path / "tests").mkdir()
    (tmp_path / "results").mkdir()
    (tmp_path / "empty").mkdir()
    (tmp_path / "tests" / "test_x.py").write_text("def test_real():\n    pass\n", encoding="utf-8")
    (tmp_path / "tests" / "x.tftest.hcl").write_text('run "alarms" {\n}\n', encoding="utf-8")
    (tmp_path / "results" / "r.json").write_text("{}\n", encoding="utf-8")
    return tmp_path


def sound():
    claims = []
    for number, claim_id in enumerate(claims_check.IDS):
        claims.append({
            "id": claim_id, "acceptance": claims_check.ACCEPTANCE[number % 8], "requirement": "r",
            "risk": "k", "test": ["tests/test_x.py::test_real"], "evidence": ["results/r.json"],
            "evidence_ids": [], "status": "met", "confirmed_by": "ci",
        })
    return claims


def write(root, claims):
    text = claims if isinstance(claims, str) else yaml.safe_dump(claims)
    (root / claims_check.CLAIMS).write_text(text, encoding="utf-8")


def test_committed_claims_pass():
    assert claims_check.faults() == []
    assert claims_check.main() == 0


def test_sound_claims_pass(root):
    claims = sound()
    claims[0]["test"] = ["tests/x.tftest.hcl::alarms", "tests/test_x.py"]
    write(root, claims)
    assert claims_check.faults(root) == []
    assert claims_check.main(root=root) == 0


@pytest.mark.parametrize("change, message", [
    ({"test": ["tests/test_none.py"]}, "no such file"),
    ({"test": ["tests/test_x.py::test_rea"]}, "no such test"),
    ({"test": ["tests/x.tftest.hcl::function"]}, "no such test"),
    ({"test": []}, "non-empty list"),
    ({"test": "tests/"}, "non-empty list"),
    ({"test": ["manual: look"]}, "confirmed_by: owner"),
    ({"evidence": ["results/none.json"]}, "it is 'not met'"),
    ({"evidence": ["results/none.json"], "status": "not run"}, "it is 'not met'"),
    ({"evidence": ["empty/"]}, "it is 'not met'"),
    ({"evidence": ["results/r.json", "results/none.json"]}, "it is 'not met'"),
    ({"evidence": []}, "evidence is not"),
    ({"evidence": ["../results/r.json"]}, "inside the brief"),
    ({"evidence": ["/etc/hostname"]}, "inside the brief"),
    ({"status": "not run"}, "'not run', but"),
    ({"status": "tested locally"}, "is not one of"),
    ({"risk": " "}, "risk is empty"),
    ({"requirement": None}, "requirement is empty"),
    ({"confirmed_by": "me"}, "is not one of"),
    ({"extra": 1}, "unknown fields"),
])
def test_planted_fault_fails(root, change, message):
    claims = sound()
    claims[2].update(copy.deepcopy(change))
    write(root, claims)
    assert any(message in fault and fault.startswith("C19-03") for fault in claims_check.faults(root))
    assert claims_check.main(root=root) == 1


@pytest.mark.parametrize("field", claims_check.REQUIRED)
def test_missing_field_fails(root, field):
    claims = sound()
    del claims[1][field]
    write(root, claims)
    assert claims_check.main(root=root) == 1


@pytest.mark.parametrize("damage, message", [
    (lambda c: c.pop(4), "C19-05: the claim is missing"),
    (lambda c: c.append(dict(c[0])), "used twice"),
    (lambda c: [x.update(acceptance="P") for x in c if x["acceptance"] == "A5"], "A5"),
])
def test_damaged_list_fails(root, damage, message):
    claims = sound()
    damage(claims)
    write(root, claims)
    assert any(message in fault for fault in claims_check.faults(root))


@pytest.mark.parametrize("text", ["", "a: [", "claims: []\n", "- id: C19-01\n  id: C19-02\n", "- text\n"])
def test_unreadable_file_fails(root, text):
    write(root, text)
    assert claims_check.faults(root)
    assert claims_check.main(root=root) == 1


def test_missing_file_fails(tmp_path):
    assert claims_check.main(root=tmp_path) == 1


def test_an_argument_is_refused():
    assert claims_check.main(["x"]) == 2


TAGGED = "2026-01-02T00:00:00Z"
CONTROL = claims_check.DATED[0][0]


def dated(root, name, field, *times, plan="p"):
    (root / name).parent.mkdir(parents=True, exist_ok=True)
    (root / name).write_text("".join(json.dumps({field: t, "plan_sha256": plan}) + "\n" for t in times),
                             encoding="utf-8")


def tag(root):
    (root / claims_check.TAG_RECORD).write_text(json.dumps({"tagged_at": TAGGED, "plan_sha256": "p"}),
                                                encoding="utf-8")


def test_rows_newer_than_the_tag_pass(root):
    write(root, sound())
    tag(root)
    for name, field in claims_check.DATED:
        dated(root, name, field, "2026-01-02T00:00:01Z")
    assert claims_check.faults(root) == []


@pytest.mark.parametrize("name, field", claims_check.DATED)
@pytest.mark.parametrize("when, plan, message", [
    (TAGGED, "p", "1 of 2 lines not newer"),
    ("2026-01-01T23:59:59Z", "p", "1 of 2 lines not newer"),
    ("2026-01-03T00:00:00Z", "q", "another plan hash"),
    ("2026-01-03T00:00:00", "p", "without a readable"),
    (None, "p", "without a readable"),
])
def test_bad_row_fails(root, name, field, when, plan, message):
    write(root, sound())
    tag(root)
    dated(root, name, field, "2026-01-03T00:00:00Z")
    first = (root / name).read_text(encoding="utf-8")
    dated(root, name, field, when, plan=plan)
    (root / name).write_text(first + (root / name).read_text(encoding="utf-8"), encoding="utf-8")
    assert any(message in f and f.startswith(f"C19-05: {name}") for f in claims_check.faults(root))
    assert claims_check.main(root=root) == 1


@pytest.mark.parametrize("record", [None, "{}", "a", '{"tagged_at": "x", "plan_sha256": "p"}'])
def test_results_without_a_tag_record_fail(root, record):
    write(root, sound())
    if record is not None:
        (root / claims_check.TAG_RECORD).write_text(record, encoding="utf-8")
    dated(root, CONTROL, "occurred_at", "2026-01-03T00:00:00Z")
    assert any("cannot be read" in f for f in claims_check.faults(root))
