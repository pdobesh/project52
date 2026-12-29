"""Live suites against the fake queue of Brief 16. No AWS. Runs as `python tests/test_evals.py`.

The queue tests need brief-16/evalqueue; EVALQ_PATH may point to another copy of brief-16.
"""
import copy
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
QUEUE = Path(os.environ.get("EVALQ_PATH", ROOT.parent / "brief-16"))
sys.path.insert(0, str(ROOT))
sys.path.append(str(QUEUE))

from evals import grading, prompting, run_live, select_prompt  # noqa: E402
from evals.run_live import planfile  # noqa: E402

HAS_QUEUE = (QUEUE / "evalqueue").is_dir()
STUB = ROOT / "tests" / "fixtures" / "triage-llm-stub"


def stub_plan():
    """The plan with the placeholders filled from the stub."""
    plan = planfile.load_plan()
    manifest = json.loads((STUB / "manifest.json").read_text(encoding="utf-8"))
    for entry in plan["tasksets"].values():
        entry["taskset_sha256"] = manifest["taskset_sha256"]
    plan["golden"]["sha256"] = "0" * 64
    plan["prompt_selection"]["reserve_calls_after_an_iteration"] = 0
    return plan


def recorded():
    lines = (STUB / "responses.ndjson").read_text(encoding="utf-8").splitlines()
    return {(r["task_id"], r["trial_no"]): r["response"] for r in map(json.loads, lines)}


class PromptTest(unittest.TestCase):
    def test_no_label_or_id_in_the_request(self):
        plan = stub_plan()
        labels = [json.loads(x) for x in (STUB / "labels.ndjson").read_text(encoding="utf-8").splitlines()]
        for task in grading.load_tasks(STUB, "test").values():
            for number in (1, 2, 3, 4, 5):
                sent = json.dumps(prompting.request(f"prompt-{number:02d}", task, plan))
                for word in (task["task_id"], task["group_id"], "label", "bayes_p", "difficulty", "confuser"):
                    self.assertNotIn(word, sent)
        self.assertEqual(len(labels), 20)

    def test_parser(self):
        tool = stub_plan()["nova_lite"]["tool"]

        def answer(*inputs):
            blocks = [{"toolUse": {"name": tool["name"], "input": i}} for i in inputs]
            return {"output": {"message": {"content": blocks}}}

        good = {"fault_class": "queue_lag"}
        self.assertEqual(prompting.parse_answer(answer(good), tool), "queue_lag")
        for bad in (answer(), answer(good, good), answer({"fault_class": "other"}),
                    answer({**good, "x": 1}), {"output": {"message": {"content": [{"text": "queue_lag"}]}}}):
            self.assertIsNone(prompting.parse_answer(bad, tool))


class TagTest(unittest.TestCase):
    def runner(self, tags, plan):
        def run(command, **_):
            tag = command[-1].split(":")[0]
            done = command[3] == "show" and tag in tags
            return type("Done", (), {"returncode": 0 if done else 1,
                                     "stdout": json.dumps(plan).encode()})()
        return run

    def test_tags(self):
        plan = planfile.load_plan()
        run_live.check_tags("prompt-dev-01", plan, self.runner({"plan-b17-v1"}, plan))
        both = {"plan-b17-v1", "plan-b18-v1"}
        run_live.check_tags("scoreboard", plan, self.runner(both, plan))
        for suite, tags, tagged in (("prompt-dev-01", set(), plan), ("scoreboard", {"plan-b17-v1"}, plan),
                                    ("prompt-dev-01", both, {**plan, "tag": "other"})):
            with self.assertRaises(run_live.Refuse):
                run_live.check_tags(suite, plan, self.runner(tags, tagged))


class UnitTest(unittest.TestCase):
    def test_trials_are_not_pooled(self):
        ids = [f"t{i}" for i in range(200)]
        rows = [{"task_id": t, "trial_no": n, "is_correct": n < 3} for t in ids for n in (1, 2, 3)]
        self.assertEqual(len(rows), 600)
        outcomes = grading.task_outcomes(rows, ids, 3)
        self.assertEqual(grading.correct_interval(outcomes)[:2], (200, 200))
        with self.assertRaises(TypeError):
            grading.correct_interval(rows)
        short = grading.task_outcomes(rows[:-2], ids, 3)
        self.assertEqual((sum(short.values()), len(short), short.missing_trials), (199, 200, 2))


FROZEN = ROOT.parent / "brief-16" / "fixtures" / "labsim" / "v1" / "triage-llm-v1"


class FitTest(unittest.TestCase):
    def test_changed_task_file_is_refused(self):
        with tempfile.TemporaryDirectory() as folder:
            copied = Path(folder) / "set"
            shutil.copytree(STUB, copied)
            with (copied / "tasks.ndjson").open("ab") as file:
                file.write(b"\n")
            with self.assertRaises(ValueError):
                grading.load_tasks(copied, "test")

    @unittest.skipUnless(HAS_QUEUE, "brief-16/evalqueue is not in this checkout")
    def test_imports_with_the_standard_library_only(self):
        """evals-live.yml installs the packages of brief-16 only, and brief-16 has an `evals` folder too."""
        env = {**os.environ, "PYTHONPATH": str(QUEUE), "PYTHONDONTWRITEBYTECODE": "1"}
        code = ("import sys; import evalqueue, evals.run_live as r; "
                "assert r.__file__.startswith(sys.argv[1])")
        done = subprocess.run([sys.executable, "-S", "-c", code, str(ROOT)], cwd=ROOT, env=env,
                              capture_output=True, text=True, timeout=120)
        self.assertEqual(done.returncode, 0, done.stderr)

    @unittest.skipUnless(FROZEN.is_dir(), "the frozen set is not in this checkout")
    def test_frozen_set_fits_the_plan_and_no_prompt_names_a_label(self):
        plan = planfile.load_plan()
        sizes = {split: len(grading.load_tasks(FROZEN, split)) for split in ("development", "test")}
        self.assertEqual(sizes, {"development": 60, "test": 200})
        for split in sizes:
            tasks = grading.load_tasks(FROZEN, split)
            grading.Grader(FROZEN, tasks)
            for task in tasks.values():
                text = prompting.request("prompt-01", task, plan)["messages"][0]["content"][0]["text"]
                incident = text.split("Incident:")[1]
                for word in (task["task_id"], task["group_id"], *prompting.CLASSES):
                    self.assertNotIn(word, incident)
                    self.assertNotIn(word.replace("_", " "), incident)


@unittest.skipUnless(HAS_QUEUE, "brief-16/evalqueue is not in this checkout")
class QueueTest(unittest.TestCase):
    def run_suite(self, suite, plan, split, lock=run_live.LOCK_PATH, used=0):
        from evalqueue import Queue
        from evalqueue.fake import FakeBackend

        tasks = grading.load_tasks(STUB, split)
        answers, trials = recorded(), {}
        texts = {prompting.task_json(t): i for i, t in tasks.items()}

        def respond(request):
            text = request["messages"][0]["content"][0]["text"]
            task_id = next(i for body, i in texts.items() if body in text)
            trials[task_id] = trials.get(task_id, 0) + 1
            return answers[(task_id, trials[task_id])]

        backend = FakeBackend(respond, run_id="b17-20270113T220000Z-5e6f7a8b", used=used)

        def open_queue(name, plan_hash, config_hash):
            return Queue(f"b17-{name}", backend, plan_hash, config_hash, 1)

        code = run_live.run_suite(suite, plan, STUB, open_queue, lock)
        rows = [json.loads(line) for name, body in backend.store.items() if name.startswith("attempts/")
                for line in body.decode().splitlines()]
        return code, backend, rows

    def test_dry_run_of_both_suites(self):
        plan = stub_plan()
        code, backend, rows = self.run_suite("prompt-dev-01", plan, "development")
        self.assertEqual((code, len(backend.requests), len(rows)), (0, 8, 8))
        lock = select_prompt.select(rows, plan, list(grading.load_tasks(STUB, "development")))
        self.assertEqual(lock["prompt"], "prompt-01")
        self.assertFalse(lock["tuning_finished"])
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "prompt-lock.json"
            path.write_text(json.dumps(lock), encoding="utf-8")
            with self.assertRaises(run_live.Refuse):
                self.run_suite("scoreboard", plan, "test", path)
            lock = {**lock, "tuning_finished": True}
            path.write_text(json.dumps(lock), encoding="utf-8")
            code, backend, rows = self.run_suite("scoreboard", plan, "test", path)
            self.assertEqual((code, len(backend.requests), len(rows)), (0, 24, 48))
            path.write_text(json.dumps({**lock, "config_hash": "0" * 64}), encoding="utf-8")
            with self.assertRaises(run_live.Refuse):
                self.run_suite("scoreboard", plan, "test", path)

    def test_refusals(self):
        plan = stub_plan()
        unfilled = copy.deepcopy(plan)
        unfilled["golden"]["sha256"] = "TO_FILL"
        for suite, used_plan in (("prompt-dev-01", unfilled), ("prompt-dev-11", plan), ("other", plan)):
            with self.assertRaises(run_live.Refuse):
                self.run_suite(suite, used_plan, "development")
        plan["prompt_selection"]["reserve_calls_after_an_iteration"] = 600
        with self.assertRaises(run_live.Refuse) as caught:
            self.run_suite("prompt-dev-01", plan, "development", used=1195)
        self.assertEqual(caught.exception.code, 3)

    def test_broken_tool_use_is_a_wrong_row_and_other_errors_stop(self):
        from evalqueue import ModelCallError, Queue
        from evalqueue.fake import FakeBackend

        for text, want in (("model call: ModelErrorException", 0), ("model call: ThrottlingException", 1)):
            def respond(request, text=text):
                raise ModelCallError(text)

            backend = FakeBackend(respond, run_id="b17-20270113T220000Z-5e6f7a8b")
            code = run_live.run_suite("prompt-dev-00", stub_plan(), STUB,
                                      lambda n, p, c: Queue(f"b17-{n}", backend, p, c, 1))
            rows = [json.loads(line) for name, body in backend.store.items()
                    if name.startswith("attempts/") for line in body.decode().splitlines()]
            self.assertEqual((code, len(rows)), (want, 0 if want else 3))
            self.assertTrue(all(r["outcome"] == "no_answer" and r["violation"] for r in rows))

    def test_smoke_suite(self):
        code, backend, _ = self.run_suite("prompt-dev-00", stub_plan(), "development")
        self.assertEqual((code, len(backend.requests)), (0, 3))


if __name__ == "__main__":
    unittest.main()
