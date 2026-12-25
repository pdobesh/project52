"""The live leg without AWS: prompt, parser, plan guard, and dry runs against the stand-in of evalqueue."""

import copy
import hashlib
import json
import subprocess
import sys
from pathlib import Path

import pytest

from b18_live import complete, grading, request, run
from plan import planfile

ROOT = Path(__file__).resolve().parents[1]
BRIEF16 = ROOT.parent / "brief-16"
CASES = json.loads((ROOT / "fixtures/llm/responses.json").read_text(encoding="utf-8"))["cases"]
RUN_ID = "b18-20270113T220000Z-5e6f7a8b"
LABEL_FIELDS = ("label_observed", "fault_class", "ambiguous", "confuser_class", "difficulty", "bayes_p")
SPLITS = {"development": 3, "calibration": 5, "test": 5}


@pytest.fixture(scope="session")
def evalqueue():
    sys.path.append(str(BRIEF16))
    try:
        module = pytest.importorskip("evalqueue")
        import evalqueue.contract  # noqa: F401
        import evalqueue.fake  # noqa: F401
    finally:
        # brief-16/ also holds folders named evals, plan and sim.
        sys.path.remove(str(BRIEF16))
    return module


@pytest.fixture
def folder(tmp_path):
    """A small task set in the shape of triage-llm-v1. The last test task is ambiguous."""
    tasks, labels = [], []
    for split, count in SPLITS.items():
        for number in range(count):
            task_id = hashlib.sha256(f"stub/{split}/{number}".encode()).hexdigest()[:16]
            row = {"task_id": task_id, "group_id": "0" * 16, "variant_no": 1, "split": split}
            row |= {"service": "api", "summary": "api: stub", "ts": "2027-01-04T08:15:00Z"}
            row |= {f"x_{i:02d}": 0.5 for i in range(1, 11)} | {f"f_{i:02d}": 9.875 for i in range(1, 7)}
            tasks.append(row)
            labels.append(
                {
                    "task_id": task_id,
                    "label_observed": "crash_loop",
                    "fault_class": "crash_loop",
                    "ambiguous": split == "test" and number == 4,
                }
            )
    sums = []
    for name, rows in (("labels.ndjson", labels), ("tasks.ndjson", tasks)):
        body = "".join(json.dumps(row, sort_keys=True) + "\n" for row in rows).encode()
        (tmp_path / name).write_bytes(body)
        sums.append(f"{hashlib.sha256(body).hexdigest()}  {name}\n")
    (tmp_path / "SHA256SUMS").write_bytes("".join(sums).encode())
    return tmp_path


@pytest.fixture
def config():
    small = request.load_config()
    small["awaiting_owner"] = []
    small["suites"] = {
        "smoke": {"splits": {"development": 2}},
        "llm-samples": {"splits": {"calibration": 5, "test": 5}},
    }
    return small


def plan_for(config, folder):
    inference = config["request"]["inference"]
    return {
        "llm": {
            "model_id": config["request"]["model_id"],
            "temperature": inference["temperature"],
            "max_tokens": inference["maxTokens"],
            "prompt_sha256": request.prompt_sha256(),
            "config_hash": request.config_hash(config),
            "samples_per_task": config["samples_per_task"],
            "splits": config["suites"]["llm-samples"]["splits"],
        },
        "tasksets": {"llm": {"taskset_sha256": run.taskset_sha256(folder)}},
    }


def answer(name="crash_loop"):
    response = copy.deepcopy(CASES[0]["response"])
    response["output"]["message"]["content"][0]["toolUse"]["input"]["fault_class"] = name
    return response


class Runner:
    """Runs a suite against FakeBackend; keeps store and budget between runs, as AWS would."""

    def __init__(self, evalqueue, config, folder):
        self.evalqueue, self.config, self.folder = evalqueue, config, folder
        self.plan = plan_for(config, folder)
        self.store, self.budget, self.opened = {}, {"calls": 0}, 0

    def __call__(self, responses, suite="llm-samples", resume=False, **options):
        self.backend = self.evalqueue.fake.FakeBackend(
            responses, run_id=RUN_ID, store=self.store, budget=self.budget, **options
        )

        def open_queue(name, plan_hash, conf_hash, max_calls):
            self.opened += 1
            return self.evalqueue.Queue(
                f"b18-{name}", self.backend, plan_hash, conf_hash, max_calls, resume=resume
            )

        return run.run_suite(suite, self.plan, self.config, self.folder, open_queue)

    def rows(self):
        lines = [
            json.loads(line)
            for name in sorted(self.store)
            if name.startswith("attempts/")
            for line in self.store[name].splitlines()
        ]
        return [r for r in lines if "pred" not in r], [r for r in lines if "pred" in r]


@pytest.fixture
def runner(evalqueue, config, folder):
    return Runner(evalqueue, config, folder)


# Prompt, parser, configuration


@pytest.mark.parametrize("case", CASES, ids=lambda case: case["name"])
def test_parser(case):
    assert request.parse(case["response"]) == case["pred"]


def leaks(text, task):
    """Field names and values of the task line and its label that a prompt must not show."""
    hidden = [task[name] for name in ("task_id", "group_id", "split", "ts")]
    names = [name for name in LABEL_FIELDS if name in text]
    fingerprint = ["fingerprint"] if "9.875" in text or "f_01" in text else []
    return names + [value for value in hidden if value in text] + fingerprint


def prompt(task, config):
    return request.build(task, config)["messages"][0]["content"][0]["text"]


def test_prompt_shows_only_the_allowed_fields(folder, config, monkeypatch):
    task = grading.load_tasks(folder)[0]
    text = prompt(task, config)
    assert leaks(text, task) == [] and "{{TASK}}" not in text
    # Classes only as the complete list, once each, in alphabetical order.
    positions = [text.index(name) for name in request.CLASSES]
    assert positions == sorted(positions) and all(text.count(name) == 1 for name in request.CLASSES)
    # Positive control: a leaked field is found.
    monkeypatch.setattr(request, "FIELDS", request.FIELDS + ("ts", "label_observed"))
    leaked = prompt({**task, "label_observed": "crash_loop"}, config)
    assert {"label_observed", task["ts"]} <= set(leaks(leaked, task))


def test_request_forces_the_tool_and_sends_the_configured_inference(folder, config):
    built = request.build(grading.load_tasks(folder)[0], config)
    assert built["toolConfig"]["toolChoice"] == {"tool": {"name": "report_fault"}}
    assert built["inferenceConfig"] == config["request"]["inference"]
    assert set(built["inferenceConfig"]) == {"maxTokens", "temperature"}


def test_config_hash_follows_the_decisive_values_only(config):
    before = request.config_hash(config)
    assert request.config_hash(request.load_config()) == before  # remark and suites do not count
    config["request"]["inference"]["temperature"] = 0.1
    assert request.config_hash(config) != before


def test_committed_suites():
    committed = request.load_config()
    samples = committed["samples_per_task"]
    planned = {name: sum(s["splits"].values()) * samples for name, s in committed["suites"].items()}
    assert planned == {"smoke": 40, "llm-samples": 1600}
    assert not set(committed["suites"]["smoke"]["splits"]) & set(committed["suites"]["llm-samples"]["splits"])


def test_configuration_is_that_of_the_plan():
    """Only fields that still wait to be filled may differ from the committed plan."""
    committed, plan = request.load_config(), planfile.load_plan()
    path = ROOT / committed["taskset"]["path"]
    if not path.is_dir():
        pytest.skip("triage-llm-v1 is not there")
    waiting = set(planfile.unfilled(plan))
    differs = [p.removeprefix("the plan differs in ") for p in run.problems(plan, committed, path) if "differs" in p]
    assert set(differs) <= waiting
    smoke = committed["suites"]["smoke"]["splits"]
    assert list(smoke) == [plan["smoke"]["split"]]
    assert smoke["development"] * committed["samples_per_task"] <= plan["smoke"]["max_calls"]
    assert f"At least {complete.SMOKE_MIN_READABLE} of 40" in plan["smoke"]["go"]


def test_frozen_task_set_gives_the_planned_tasks():
    committed = request.load_config()
    path = ROOT / committed["taskset"]["path"]
    if not path.is_dir():
        pytest.skip("triage-llm-v1 is not there")
    tasks = grading.load_tasks(path)
    chosen = {suite: [t["task_id"] for t in run.planned_tasks(suite, committed, tasks)] for suite in run.SUITES}
    assert (len(chosen["llm-samples"]), len(chosen["smoke"])) == (400, 10)
    assert not set(chosen["llm-samples"]) & set(chosen["smoke"])


# Guards before the first call


def test_a_value_that_waits_for_the_owner_stops_the_run(runner, capsys):
    runner.config["awaiting_owner"] = ["request.inference.temperature"]
    assert runner(lambda _: answer()) == 2
    assert runner.opened == 0 and "request.inference.temperature" in capsys.readouterr().err


@pytest.mark.parametrize("path", ["llm.prompt_sha256", "llm.config_hash", "llm.temperature", "tasksets.llm.taskset_sha256"])
def test_a_plan_with_another_value_stops_the_run(runner, path, capsys):
    *parents, last = path.split(".")
    part = runner.plan
    for name in parents:
        part = part[name]
    part[last] = "TO_FILL"
    assert runner(lambda _: answer()) == 2
    assert runner.opened == 0 and path in capsys.readouterr().err


def test_an_unfilled_field_that_is_not_compared_stops_the_run(runner, capsys):
    runner.plan["certificate"] = {"x": "TO_FILL"}
    assert runner(lambda _: answer()) == 2
    assert runner.opened == 0 and "unfilled in the plan: certificate.x" in capsys.readouterr().err


def test_a_filled_but_different_value_stops_the_run(runner, capsys):
    runner.plan["llm"]["prompt_sha256"] = "0" * 64
    assert runner(lambda _: answer()) == 2
    assert runner.opened == 0 and "the plan differs in llm.prompt_sha256" in capsys.readouterr().err


def test_changed_labels_are_refused(folder):
    assert grading.load_labels(folder)
    (folder / "labels.ndjson").write_bytes(b"{}\n")
    with pytest.raises(ValueError, match="SHA256SUMS"):
        grading.load_labels(folder)


# Dry runs


def test_contract_cases(evalqueue):
    assert evalqueue.contract.run_cases() == []


def test_full_run_is_complete_and_valid(runner, folder, config):
    assert runner(lambda _: answer()) == 0
    results, predictions = runner.rows()
    assert (len(results), len(predictions), runner.budget["calls"]) == (40, 40, 40)
    assert {r["plan_sha256"] for r in results} == {planfile.plan_sha256(runner.plan)}
    # The ambiguous task is wrong although every answer equals its label.
    assert sum(r["is_correct"] for r in results) == 36
    jsonschema = pytest.importorskip("jsonschema")
    for name, rows in (("eval-result-v1", results), ("predictions-v1", predictions)):
        schema = json.loads((BRIEF16 / f"contracts/{name}.schema.json").read_text(encoding="utf-8"))
        for row in rows:
            jsonschema.Draft202012Validator(schema).validate(row)

    def check(results, predictions):
        return complete.findings(
            "llm-samples",
            results,
            predictions,
            grading.load_tasks(folder),
            config,
            planfile.plan_sha256(runner.plan),
            run.taskset_sha256(folder),
        )

    assert check(results, predictions) == []
    assert check(results[1:], predictions) == ["result lines: 1 of 40 missing"]
    assert check(results + results[:1], predictions) == ["result lines: a task and trial twice"]
    assert check([{**results[0], "plan_sha256": None}, *results[1:]], predictions) == [
        "result lines: unexpected plan_sha256"
    ]
    assert check(results, [{**predictions[0], "pred": "abstain"}, *predictions[1:]]) == [
        "an outcome does not fit the predicted class"
    ]


def test_resume_repeats_nothing(runner):
    assert runner(lambda _: answer(), minutes=5) == 75
    assert 0 < runner.budget["calls"] < 40
    assert runner(lambda _: answer(), resume=True) == 0
    assert runner.budget["calls"] == 40 and len(runner.rows()[0]) == 40


def test_resume_with_another_temperature_is_refused(runner):
    assert runner(lambda _: answer(), minutes=5) == 75
    first = runner.budget["calls"]
    runner.config["request"]["inference"]["temperature"] = 0.1
    runner.plan = plan_for(runner.config, runner.folder)
    assert runner(lambda _: answer(), resume=True) == 2
    assert runner.budget["calls"] == first


def test_a_failed_call_is_repeated_once(runner, evalqueue):
    def fail_first(_request):
        if len(runner.backend.requests) == 1:
            raise evalqueue.ModelCallError("model call: ThrottlingException")
        return answer()

    assert runner(fail_first, suite="smoke") == 0
    assert runner.budget["calls"] == 9 and len(runner.rows()[0]) == 8


def test_an_outage_ends_the_run_after_two_calls(runner, evalqueue):
    def fail(_request):
        raise evalqueue.ModelCallError("model call: ServiceUnavailableException")

    assert runner(fail, suite="smoke") == 1
    assert runner.budget["calls"] == 2 and runner.rows() == ([], [])


def test_an_unreadable_answer_is_not_repeated(runner, evalqueue):
    def answers(_request):
        if len(runner.backend.requests) == 1:
            raise evalqueue.ModelCallError("model call: ModelErrorException: invalid sequence as part of ToolUse")
        return CASES[3]["response"]  # no tool call

    assert runner(answers, suite="smoke") == 0
    results, predictions = runner.rows()
    assert runner.budget["calls"] == 8
    assert {(r["outcome"], r["violation"], r["is_correct"]) for r in results} == {("no_answer", True, False)}
    assert {p["pred"] for p in predictions} == {"abstain"}


def test_rows_and_log_hold_no_text_of_the_answer(runner, capsys):
    secret = copy.deepcopy(CASES[1]["response"])
    secret["output"]["message"]["content"][0]["text"] = "SECRET-ANSWER"
    assert runner(lambda _: secret, suite="smoke") == 0
    out = capsys.readouterr()
    assert "SECRET-ANSWER" not in json.dumps(runner.rows()) + out.out + out.err


def test_smoke_verdict():
    def rows(preds):
        return [{"task_id": str(i // 4), "pred": pred} for i, pred in enumerate(preds)]

    varied = ["queue_lag"] + ["crash_loop"] * 35
    assert complete.smoke_findings(rows(varied + ["abstain"] * 4)) == ([], [])
    assert complete.smoke_findings(rows(varied[:-1] + ["abstain"] * 5))[0] == ["only 35 of 40 answers readable"]
    assert complete.smoke_findings(rows(["crash_loop"] * 40)) == (
        [],
        ["all samples of every task agree: the temperature may have had no effect"],
    )


def test_script_has_lf_and_the_modules_load_without_aws():
    script = (ROOT / "evals/run_live.sh").read_bytes()
    assert b"\r" not in script and script.startswith(b"#!/usr/bin/env bash\n")
    code = "import sys, b18_live.run, b18_live.complete; sys.exit('boto3' in sys.modules or 'evalqueue' in sys.modules)"
    assert subprocess.run([sys.executable, "-c", code], cwd=ROOT).returncode == 0
