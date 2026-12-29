"""Release plan, claims and README builder. Runs as `python tests/test_plan.py`."""
import copy
import hashlib
import json
import re
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for extra in (ROOT, ROOT / "plan", ROOT / "tools"):
    sys.path.append(str(extra))

import build_readme  # noqa: E402
import planfile  # noqa: E402

PLAN = planfile.load_plan()


class PlanTest(unittest.TestCase):
    def test_hash_ignores_layout_and_key_order(self):
        with tempfile.TemporaryDirectory() as folder:
            other = Path(folder) / "plan.yaml"
            other.write_text(json.dumps(dict(reversed(list(PLAN.items())))), encoding="utf-8")
            self.assertEqual(planfile.plan_sha256(PLAN), planfile.plan_sha256(planfile.load_plan(other)))
        changed = copy.deepcopy(PLAN)
        changed["canary"]["weight"] = 0.2
        self.assertNotEqual(planfile.plan_sha256(PLAN), planfile.plan_sha256(changed))

    def test_plan_is_complete_and_matches_the_pinned_sets(self):
        lock = json.loads((ROOT / "config" / "tasksets.lock.json").read_text(encoding="utf-8"))
        for taskset_id, entry in PLAN["tasksets"].items():
            self.assertEqual(entry, lock[taskset_id])
            self.assertEqual(planfile.problems(PLAN, ROOT / entry["path"], taskset_id), [])
        golden = (ROOT / "handover" / "golden-ids-v1.txt").read_bytes()
        self.assertEqual(PLAN["golden"]["sha256"], hashlib.sha256(golden).hexdigest())

    def test_placeholders_block_a_live_run(self):
        changed = json.loads(json.dumps(PLAN))
        changed["tasksets"]["triage-v1"]["taskset_sha256"] = "TO_FILL"
        self.assertIn("unfilled field: tasksets.triage-v1.taskset_sha256", planfile.problems(changed))

    def test_no_open_proposal(self):
        self.assertEqual(PLAN["approval"]["not_approved"], [])

    def test_claims(self):
        claims = json.loads((ROOT / "validation" / "claims.yaml").read_text(encoding="utf-8"))["claims"]
        self.assertEqual(len({c["id"] for c in claims}), 10)
        for claim in claims:
            self.assertTrue(all(claim[k] for k in ("requirement", "risk", "test", "evidence")))
            if not (ROOT / claim["evidence"]).exists():
                self.assertEqual(claim["status"], "not met")


def row(task, arm, correct, trial=1, taskset="a" * 64):
    return {"task_id": task, "arm": arm, "trial_no": trial, "is_correct": correct,
            "outcome": "correct" if correct else "wrong", "cost_usd": "0", "latency_ms": 1.0,
            "source": "sim", "taskset_sha256": taskset, "plan_sha256": planfile.plan_sha256(PLAN)}


class ReadmeTest(unittest.TestCase):
    def setUp(self):
        self.text = (ROOT / "README.md").read_text(encoding="utf-8")

    def test_without_results_there_is_no_number(self):
        with tempfile.TemporaryDirectory() as folder:
            built = build_readme.build(self.text, Path(folder), PLAN)
            self.assertEqual(built, build_readme.build(built, Path(folder), PLAN))
        section = built.split("## Counts with intervals")[1].split("## Cost")[0]
        self.assertIsNone(re.search(r"\d", section))
        self.assertIn("Not run.", section)

    def test_scoreboard_counts_tasks(self):
        rows = [row(f"t{i}", "rules", i < 2) for i in range(4)]
        rows += [row(f"t{i}", "llm", True, trial) for i in range(4) for trial in (1, 2, 3)]
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "b17-scoreboard.ndjson"
            path.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
            table = build_readme.scoreboard(Path(folder), PLAN)
            self.assertIn("|llm|4 of 4|", table)
            self.assertIn("+2 of 4 (2 better, 0 worse)", table)
            self.assertIn("for one call it is 0.0000", table)
            (Path(folder) / "b17-scoreboard-offline.ndjson").write_text(
                "".join(json.dumps(r) + "\n" for r in rows[:4]), encoding="utf-8")
            self.assertIn("the rules fail on 2 of 4 test tasks", build_readme.baseline(Path(folder), PLAN))
            (Path(folder) / "b17-scoreboard-offline.ndjson").unlink()
            path.write_text(json.dumps({**rows[0], "plan_sha256": hashlib.sha256(b"x").hexdigest()}) + "\n",
                            encoding="utf-8")
            with self.assertRaises(ValueError):
                build_readme.scoreboard(Path(folder), PLAN)


if __name__ == "__main__":
    unittest.main()
