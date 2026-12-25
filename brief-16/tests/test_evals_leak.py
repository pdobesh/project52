"""The prompt code opens no label file, no dgp.yaml and none of the code that knows them."""
import subprocess
import sys

from plan.planfile import ROOT

# An audit hook sees every open() and import of the process, whatever library does it.
WATCH = """
import sys
opened = []
sys.addaudithook(lambda event, args: opened.append(str(args[0])) if event == "open" else None)
{body}
bad = [p for p in opened if any(w in p for w in ("labels", "dgp", "triage"))]
bad += [m for m in sys.modules if m.split(".")[0] in ("labsim", "evalstats") or m == "evals.grading"]
print("BAD" if bad else "OK")
"""

PROMPT = """
from evals import prompting
task = {"service": "api", "summary": "made up", **{f"x_{i:02d}": 0.5 for i in range(1, 11)}}
for arm in prompting.ARMS:
    prompting.request(arm, task, "model", {})
prompting.parse_answer('{"fault_class": "queue_lag"}')
"""


def verdict(body):
    done = subprocess.run([sys.executable, "-c", WATCH.replace("{body}", body)], cwd=ROOT,
                          capture_output=True, text=True, check=True)
    return done.stdout.strip()


def test_prompt_code_opens_no_labels():
    assert verdict(PROMPT) == "OK"


def test_the_watch_finds_a_planted_read(tmp_path):
    path = tmp_path / "labels.ndjson"
    path.write_text("{}\n")
    assert verdict(PROMPT + f"open({str(path)!r}).close()\n") == "BAD"


def test_the_watch_finds_a_planted_import():
    assert verdict(PROMPT + "import evals.grading\n") == "BAD"


def test_only_grading_names_the_label_file():
    named = [p.name for p in (ROOT / "evals").glob("*.py") if '"labels.ndjson"' in p.read_text(encoding="utf-8")]
    assert sorted(named) == ["dry_run.py", "grading.py"]  # dry_run writes a made-up one
