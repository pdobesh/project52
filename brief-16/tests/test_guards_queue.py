import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "ci"))

import guards


def findings(tmp_path, name, text):
    path = tmp_path / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return guards.guard_queue(guards.Repo(tmp_path, [name]))


PYTHON = 'import boto3\nboto3.client("bedrock-runtime").converse(modelId="m")\n'
SHELL = "aws bedrock-runtime converse --model-id m\n"


@pytest.mark.parametrize("name,text", [("brief-20/evals/agent.py", PYTHON), ("brief-18/evals/run_live.sh", SHELL)])
def test_a_direct_model_call_is_found(tmp_path, name, text):
    assert findings(tmp_path, name, text)


@pytest.mark.parametrize("name,text", [
    ("brief-16/evalqueue/aws.py", PYTHON),
    ("brief-20/tests/test_agent.py", PYTHON),
    ("brief-20/evals/agent.py", "def run(call):\n    return call(modelId=\"m\")\n"),
    ("brief-18/evals/run_live.sh", "# aws bedrock-runtime converse is what evalqueue does\n"),
])
def test_the_queue_stubs_and_comments_pass(tmp_path, name, text):
    assert findings(tmp_path, name, text) == []
