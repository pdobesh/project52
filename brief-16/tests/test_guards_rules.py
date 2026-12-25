"""Every guard finds a planted fault and leaves its clean twin alone."""

import gzip
import io
import json
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

BRIEF = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BRIEF / "ci"))

import guards
from repofiles import repo_files

CI = (BRIEF.parent / guards.CI).read_text(encoding="utf-8")
ADR = (BRIEF.parent / guards.ADR).read_text(encoding="utf-8")
# Written as literal bytes, so that no test needs the module.
PICKLE_4 = b"\x80\x04\x95\x05\x00\x00\x00\x00\x00\x00\x00]\x94K\x01a."
PICKLE_0 = b"(lp0\nI1\naI2\na."
EU_MODEL = ".".join(["eu", "amazon", "nova-lite-v1:0"])


def plant(tmp_path, files):
    for name, content in files.items():
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content if isinstance(content, bytes) else content.encode())
    return guards.Repo(tmp_path, files)


def zipped(name, data):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr(name, data)
    return buffer.getvalue()


# pickle

@pytest.mark.parametrize("name, data", [
    ("model.pkl", b"anything"),
    ("model.joblib", b"anything"),
    ("model.bin", PICKLE_4),
    ("old.txt", PICKLE_0),
    ("model.dat", gzip.compress(PICKLE_4)),
    ("weights.bin", zipped("archive/data.pkl", b"x")),
    ("rows.npy", b"\x93NUMPY\x01\x00v\x00{'descr': '|O', 'fortran_order': False, 'shape': (1,), }\n"),
])
def test_pickle_file_is_found(tmp_path, name, data):
    assert guards.guard_pickle(plant(tmp_path, {name: data}))


@pytest.mark.parametrize("name, data", [
    ("notes.md", b"A pickle file such as model.pkl is refused. import pickle never happens.\n"),
    ("rows.ndjson", b'{"a":1}\n'),
    ("empty.txt", b""),
    ("model.onnx", b"\x08\x07\x12\x04test"),
    ("rows.npy", b"\x93NUMPY\x01\x00v\x00{'descr': '<f8', 'fortran_order': False, 'shape': (1,), }\n"),
    ("package.whl", zipped("a.txt", b"text")),
    ("numbers.txt", b"1.\n"),
])
def test_other_file_is_no_pickle(tmp_path, name, data):
    assert guards.guard_pickle(plant(tmp_path, {name: data})) == []


@pytest.mark.parametrize("name, code", [
    ("a.py", "import pickle\n"),
    ("a.py", "def f():\n    from joblib import load\n"),
    ("a.py", "import importlib\nimportlib.import_module('dill')\n"),
    ("a.py", "import numpy as np\nnp.load('x.npy', allow_pickle=True)\n"),
    ("a.py", "import pandas as pd\npd.read_pickle('x')\n"),
    ("a.sh", "python -c 'import pickle; print(1)'\n"),
    ("a.ipynb", json.dumps({"cells": [{"cell_type": "code", "source": ["import pickle\n"]}]})),
])
def test_loading_code_is_found(tmp_path, name, code):
    assert guards.guard_pickle(plant(tmp_path, {name: code}))


@pytest.mark.parametrize("name, code", [
    ("a.py", '"""Never import pickle here."""\n# import pickle\nimport pickletools\nTEXT = "import pickle"\n'),
    ("a.py", "import numpy as np\nnp.load('x.npy', allow_pickle=False)\n"),
    ("a.sh", "# import pickle is banned\necho ok\n"),
    ("a.ipynb", json.dumps({"cells": [{"cell_type": "markdown", "source": ["import pickle is banned"]}]})),
])
def test_code_that_only_names_it_passes(tmp_path, name, code):
    assert guards.guard_pickle(plant(tmp_path, {name: code})) == []


# resources

def block(kind, body=""):
    return f'resource "{kind}" "x" {{\n{body}\n}}\n'


@pytest.mark.parametrize("text", [
    block("aws_nat_gateway"),
    block("aws_vpc_endpoint", 'vpc_endpoint_type = "Interface"'),
    block("aws_vpc_endpoint", "vpc_endpoint_type = var.kind"),
    block("aws_sagemaker_endpoint_configuration", "production_variants {\n initial_instance_count = 1\n}"),
    block("aws_sagemaker_mlflow_tracking_server"),
    block("aws_opensearch_domain"),
    block("aws_opensearchserverless_collection"),
    block("aws_lambda_function", 'snap_start {\n apply_on = "PublishedVersions"\n}'),
    block("aws_kms_key"),
    block("awscc_appconfig_experiment_definition"),
    block("aws_sagemaker_training_job"),
    block("aws_instance"),
    'resource "aws_s3_bucket" "a" {\n  bucket = "a"\n}\n' + block("aws_nat_gateway"),
    'module "vpc" {\n  source = "terraform-aws-modules/vpc/aws"\n}\n',
    'locals {\n  arn = "arn:aws:states:::sagemaker:createTrainingJob.sync"\n}\n',
    'resource "aws_s3_bucket" "a" {\n' + block("aws_nat_gateway"),
])
def test_banned_resource_is_found(tmp_path, text):
    assert guards.guard_resources(plant(tmp_path, {"brief-17/infra/17-serve/main.tf": text}))


@pytest.mark.parametrize("text", [
    "# no aws_nat_gateway here\n/* " + block("aws_kms_key") + " */\n",
    block("aws_vpc_endpoint", 'vpc_endpoint_type = "Gateway"'),
    block("aws_vpc_endpoint", 'service_name = "com.amazonaws.eu-north-1.s3"'),
    block("aws_sagemaker_endpoint_configuration", "production_variants {\n serverless_config {\n }\n}"),
    block("aws_lambda_function", 'snap_start {\n apply_on = "None"\n}'),
    'data "aws_kms_key" "managed" {\n  key_id = "alias/aws/s3"\n}\n',
    'module "local" {\n  source = "../shared"\n}\n',
    'variable "note" {\n  description = "never an aws_nat_gateway"\n}\n',
    block("aws_vpc", 'cidr_block = "${cidrsubnet("10.52.0.0/16", 8, 1)}"'),
])
def test_allowed_resource_passes(tmp_path, text):
    assert guards.guard_resources(plant(tmp_path, {"brief-20/infra/20-sandbox/main.tf": text})) == []


def test_banned_resource_in_json_form(tmp_path):
    bad = json.dumps({"resource": {"aws_nat_gateway": {"x": {}}}})
    good = json.dumps({"resource": {"aws_s3_bucket": {"x": {}}}})
    assert guards.guard_resources(plant(tmp_path, {"a.tf.json": bad}))
    assert guards.guard_resources(plant(tmp_path, {"a.tf.json": good})) == []


@pytest.mark.parametrize("name, text", [
    ("a.py", "client.create_training_job(TrainingJobName='x')\n"),
    ("a.sh", "aws.exe sagemaker create-training-job --training-job-name x\n"),
    ("w.yml", "jobs:\n  a:\n    steps:\n      - run: aws ec2 create-nat-gateway\n"),
    ("probe.yaml", "tests:\n  - service: sagemaker\n    operation: create_mlflow_tracking_server\n"),
])
def test_banned_call_is_found(tmp_path, name, text):
    assert guards.guard_resources(plant(tmp_path, {name: text}))


@pytest.mark.parametrize("name, text", [
    ("a.py", "# client.create_training_job()\nDENIED = ['sagemaker:CreateTrainingJob']\n"),
    ("a.sh", "# never create-training-job\necho ok\n"),
    ("policy.json.tftpl", '{"Effect": "Deny", "Action": "sagemaker:CreateTrainingJob"}'),
    ("probe.yaml", "tests:\n  - service: sagemaker\n    operation: list_mlflow_apps\n    decides: no create_training_job\n"),
])
def test_text_that_names_a_banned_call_passes(tmp_path, name, text):
    assert guards.guard_resources(plant(tmp_path, {name: text})) == []


# models

@pytest.mark.parametrize("name, text", [
    ("a.py", f"MODEL = '{EU_MODEL}'\n"),
    ("a.tf", f'locals {{\n  model = "{EU_MODEL}"\n}}\n'),
    ("a.yaml", f"model: {EU_MODEL}\n"),
    ("a.json", json.dumps({"modelId": EU_MODEL.replace("eu", "global", 1)})),
    ("p.json.tftpl", f'"arn:aws:bedrock:eu-north-1:${{account_id}}:inference-profile/{EU_MODEL}"'),
])
def test_cross_region_model_is_found(tmp_path, name, text):
    assert guards.guard_models(plant(tmp_path, {name: text}))


@pytest.mark.parametrize("name, text", [
    ("a.py", f'"""Never {EU_MODEL}."""\n# {EU_MODEL}\nMODEL = "amazon.nova-lite-v1:0"\n'),
    ("a.yaml", f"# not {EU_MODEL}\nmodel: amazon.nova-lite-v1:0\n"),
    ("a.md", f"{EU_MODEL} is out.\n"),
    ("a.json", '{"arn": "arn:aws:bedrock:eu-north-1::foundation-model/amazon.nova-lite-v1:0"}'),
])
def test_model_in_the_region_passes(tmp_path, name, text):
    assert guards.guard_models(plant(tmp_path, {name: text})) == []


# permissions

def workflows(tmp_path, ci=CI, **more):
    files = {guards.CI: ci, guards.ADR: ADR}
    files |= more.pop("files", {})
    return guards.guard_permissions(plant(tmp_path, files))


def test_the_ci_workflow_is_clean(tmp_path):
    assert workflows(tmp_path) == []


CHECKOUT = "      - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1\n"


@pytest.mark.parametrize("old, new, finding", [
    ("  guards:\n", "  guards:\n    permissions:\n      id-token: write\n", "id-token"),
    ("  heavy:\n", "  heavy:\n    permissions: write-all\n", "id-token"),
    ("permissions:\n  contents: read\n", "permissions:\n  contents: write\n", "top-level permissions"),
    ("  guards:\n", "  guards:\n    env:\n      KEY: ${{ secrets.ACCOUNT_ID }}\n", "reads a secret"),
    ("  guards:\n", "  guards:\n    env:\n      AWS_REGION: eu-north-1\n", "sets AWS_REGION"),
    ("defaults:\n", "env:\n  AWS_PROFILE: x\ndefaults:\n", "whole workflow"),
    ("python brief-16/ci/guards.py", "pip install boto3", "imports boto3"),
    ("python brief-16/ci/guards.py", "aws sts get-caller-identity", "calls the AWS CLI"),
    ("  guards:\n", "  guards:\n    environment: ds\n", "names an environment"),
    ("  pull_request:\n", "  pull_request:\n    paths: [brief-16/**]\n", "path filter"),
    ("  pull_request:\n", "  pull_request_target:\n", "pull_request_target"),
    ("    if: always()\n", "", "does not run always"),
    ("guards, terraform-checks]", "terraform-checks]", "does not need guards"),
    ("terraform-checks]", "terraform-checks, heavy]", "waits for heavy"),
    ("  guards:\n", "  guards:\n    if: github.ref == 'x'\n", "could be skipped"),
    ("  guards:\n", "  guards:\n    continue-on-error: true\n", "goes on after an error"),
    ("  guards:\n", "  guards:\n    strategy:\n      matrix: {a: [1]}\n", "has a matrix"),
    ("brief_job.py 19", "brief_job.py 18", "no job brief-19"),
    ("@6d4fd22b20465ccc0f7354476588e8df7c9ca0e0", "@v7", "is not on the list"),
    ("persist-credentials: false", "fetch-depth: 1", "keeps its credentials"),
    ("ubuntu-24.04", "ubuntu-latest", "runs-on"),
    ("    timeout-minutes: 15\n", "", "no timeout-minutes"),
])
def test_planted_fault_in_ci(tmp_path, old, new, finding):
    assert old in CI
    assert any(finding in f for f in workflows(tmp_path, CI.replace(old, new)))


def test_missing_ci_is_found(tmp_path):
    assert guards.guard_permissions(plant(tmp_path, {guards.ADR: ADR})) == [f"{guards.CI}: missing"]


OTHER = f"""on: {{workflow_dispatch: }}
permissions: {{contents: read}}
jobs:
  JOB:
    runs-on: ubuntu-24.04
    timeout-minutes: 5
    permissions: {{contents: read, id-token: write}}
    steps:
{CHECKOUT}        with: {{persist-credentials: false}}
"""


def test_token_only_for_jobs_of_the_adr(tmp_path):
    name = guards.WORKFLOWS + "evals-live.yml"
    assert workflows(tmp_path, files={name: OTHER.replace("JOB", "evals-live")}) == []
    assert any("does not name the job" in f for f in workflows(tmp_path, files={name: OTHER.replace("JOB", "other")}))


@pytest.mark.parametrize("job", ["destroy-plan-20-sandbox", "destroy-20-sandbox"])
def test_only_the_sandbox_has_destroy_jobs(tmp_path, job):
    name = guards.WORKFLOWS + "terraform.yml"
    assert workflows(tmp_path, files={name: OTHER.replace("JOB", job)}) == []
    other = job.replace("20-sandbox", "16-base")
    assert any("does not name the job" in f for f in workflows(tmp_path, files={name: OTHER.replace("JOB", other)}))


def test_offline_script_without_aws(tmp_path):
    script = """# no AWS_PROFILE and no boto3
if [ -n "${AWS_PROFILE:-}" ]; then exit 1; fi
unset AWS_REGION
python -c 'import importlib.util as u; assert not u.find_spec("boto3")'
pip install -r requirements.txt
"""
    clean = {"brief-17/ci/offline.sh": script,
             "brief-17/requirements.txt": "# no boto3\nnumpy==2.5.5\n",
             "brief-17/tests/test_a.py": "import sys\nsys.modules['boto3'] = None\n",
             "brief-17/ops/pull.py": "import boto3\n"}
    assert workflows(tmp_path, files=clean) == []


@pytest.mark.parametrize("name, text", [
    ("brief-17/ci/offline.sh", "export AWS_REGION=eu-north-1\n"),
    ("brief-17/ci/heavy.sh", "pip install boto3\n"),
    ("brief-17/ci/heavy.sh", "pip install numpy \\\n  boto3\n"),
    ("brief-17/ci/heavy.sh", "python -c 'import boto3'\n"),
    ("brief-17/ci/heavy.sh", 'echo "${AWS_REGION}"\n'),
    ("brief-17/ci/heavy.sh", "AWS_PROFILE=x ./run\n"),
    ("brief-17/ci/offline.sh", "aws s3 ls\n"),
    ("brief-17/ci/offline.sh", "pip install -r requirements-live.txt\n"),
    ("brief-17/requirements.txt", "boto3==1.45.8\n"),
    ("brief-17/tests/test_a.py", "import boto3\n"),
    ("brief-17/ci/check.py", "def f():\n    from botocore.stub import Stubber\n"),
])
def test_aws_in_offline_code_is_found(tmp_path, name, text):
    assert workflows(tmp_path, files={name: text})


def test_requirement_file_that_brings_boto3(tmp_path):
    files = {"brief-17/ci/offline.sh": "pip install -r locks/all.txt\n", "brief-17/locks/all.txt": "boto3==1.45.8\n"}
    assert any("installs boto3 from" in f for f in workflows(tmp_path, files=files))


# data

def with_contracts(tmp_path, files):
    contracts = {f"brief-16/contracts/{p.name}": p.read_bytes() for p in (BRIEF / "contracts").glob("*.schema.json")}
    return plant(tmp_path, contracts | files)


EVAL_ROW = (BRIEF / "fixtures/contracts/eval-result-v1.example.ndjson").read_text(encoding="utf-8").splitlines()[0]


def test_results_follow_the_schema(tmp_path):
    good = {"brief-17/results/b17-scoreboard.ndjson": EVAL_ROW + "\n"}
    assert guards.guard_data(with_contracts(tmp_path, good)) == []
    row = json.loads(EVAL_ROW) | {"prompt": "text"}
    bad = {"brief-17/results/b17-scoreboard.ndjson": json.dumps(row) + "\n"}
    assert guards.guard_data(with_contracts(tmp_path, bad))


def test_holdout_labels_are_found(tmp_path):
    assert guards.guard_data(plant(tmp_path, {"brief-18/x/labels.holdout.ndjson": "{}\n"}))
    assert guards.guard_data(plant(tmp_path, {"brief-18/x/tasks.holdout.ndjson": "{}\n"})) == []


SET = "brief-16/fixtures/labsim/v1/triage-llm-v1"
LEAK_TEST = {"brief-16/tests/test_x.py": "def test_no_leak():\n    pass\n"}


def frozen(tmp_path, change=None, extra=None):
    """A copy of the frozen set, with the manifest written again when a file was changed."""
    from labsim import core

    source, target = BRIEF.parent / SET, tmp_path / SET
    shutil.copytree(source, target)
    if change:
        manifest = json.loads((target / "manifest.json").read_text(encoding="utf-8"))
        change(target)
        core.write_manifest(target, taskset_id=manifest["taskset_id"], family="triage", seed=manifest["seed"],
                            splits=manifest["splits"], generator_commit=manifest["generator_commit"],
                            frozen_at=manifest["frozen_at"])
    files = {f"{SET}/{p.name}": p.read_bytes() for p in target.iterdir()}
    return guards.guard_data(with_contracts(tmp_path, files | (LEAK_TEST if extra is None else extra)))


def edit_first_task(field, value):
    def change(folder):
        from labsim import core
        rows = core.read_ndjson(folder / "tasks.ndjson")
        rows[0][field] = value
        core.write_ndjson(folder / "tasks.ndjson", rows)
    return change


def test_frozen_set_is_clean(tmp_path):
    assert frozen(tmp_path) == []


def test_planted_label_is_found(tmp_path):
    findings = frozen(tmp_path, edit_first_task("summary", "api: crash loop for 9 minutes"))
    assert any("names a class" in f for f in findings)


def test_changed_byte_is_found(tmp_path):
    def spoil(folder):
        with open(folder / "tasks.ndjson", "ab") as handle:
            handle.write(b"\n")

    shutil.copytree(BRIEF.parent / SET, tmp_path / SET)
    spoil(tmp_path / SET)
    files = {f"{SET}/{p.name}": p.read_bytes() for p in (tmp_path / SET).iterdir()}
    findings = guards.guard_data(with_contracts(tmp_path, files | LEAK_TEST))
    assert any("SHA-256 differs" in f for f in findings)


def test_frozen_set_needs_a_leak_test(tmp_path):
    assert any("no leak test" in f for f in frozen(tmp_path, extra={}))


def test_pinned_hash_has_to_match(tmp_path):
    digest = json.loads((BRIEF.parent / SET / "manifest.json").read_text(encoding="utf-8"))["taskset_sha256"]
    pin = "taskset_id: triage-llm-v1\n{}: {}\n"
    for i, value in enumerate((digest, "TO_FILL after the freeze")):
        files = {"brief-18/plan/p.yaml": pin.format("taskset_sha256", value)}
        assert frozen(tmp_path / f"good-{i}", extra=LEAK_TEST | files) == []
    for key in ("taskset_sha256", "sha256"):
        findings = frozen(tmp_path / key, extra=LEAK_TEST | {"brief-18/plan/p.yaml": pin.format(key, "0" * 64)})
        assert findings == ["brief-18/plan/p.yaml: pins another hash of triage-llm-v1"]


# files and command line

def test_untracked_files_are_read_and_ignored_ones_not(tmp_path):
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    plant(tmp_path, {".gitignore": "*.log\n", "new.py": "", "a.log": "x"})
    assert repo_files(tmp_path) == [".gitignore", "new.py"]


def test_unknown_guard_is_an_error():
    assert guards.main(["nothing"]) == 2
