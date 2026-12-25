"""Guards of the required check (brief-16/PLAN.md, step 1).

    python brief-16/ci/guards.py            all guards; exit code 1 when one finds something
    python brief-16/ci/guards.py pickle     only the named guards

The guards read every file that Git tracks or would track. A rule looks at the place where a forbidden thing
takes effect (a Terraform resource, an import, a string in code, a run step), so a document or a comment that
only names it is no finding. There is no list of exceptions: a test that needs a forbidden text builds it at
run time.
"""

from __future__ import annotations

import ast
import bz2
import io
import json
import lzma
import pickletools
import re
import sys
import zipfile
import zlib
from pathlib import Path

import yaml

from repofiles import BRIEFS, repo_files

WORKFLOWS = ".github/workflows/"
CI = WORKFLOWS + "ci.yml"
ADR = "brief-16/docs/adr/0002-oidc-jobs.md"


class Repo:
    def __init__(self, root, files):
        self.root = Path(root)
        self.files = sorted(files)

    def bytes(self, name):
        return (self.root / name).read_bytes()

    def text(self, name):
        return self.bytes(name).decode("utf-8", errors="replace")

    def named(self, *suffixes):
        return [f for f in self.files if f.endswith(suffixes)]


# Text helpers

def strip_hash_comments(text):
    """Drops # comments of shell, YAML and requirement files. A # inside quotes or inside a word stays."""
    lines = []
    for line in text.splitlines():
        quote = None
        for i, char in enumerate(line):
            if quote:
                quote = None if char == quote else quote
            elif char in "'\"":
                quote = char
            elif char == "#" and (i == 0 or line[i - 1].isspace()):
                line = line[:i]
                break
        lines.append(line)
    return "\n".join(lines)


HCL_TOKEN = re.compile(r'"(?:\\.|[^"\\\n])*"|/\*.*?\*/|(?:#|//)[^\n]*', re.S)


def strip_hcl_comments(text):
    return HCL_TOKEN.sub(lambda m: m[0] if m[0].startswith('"') else " ", text)


def hcl_blocks(text):
    """Yields (type, labels, body) of the top-level blocks of a Terraform file without comments."""
    depth, start, head = 0, 0, ""
    token = re.compile(r'"(?:\\.|[^"\\\n])*"|[{}]')
    for match in token.finditer(text):
        if match[0] == "{":
            if depth == 0:
                head, start = text[:match.start()].rsplit("\n", 1)[-1], match.end()
            depth += 1
        elif match[0] == "}":
            depth = max(depth - 1, 0)
            if depth == 0:
                words = re.findall(r'"([^"]*)"|([\w-]+)', head)
                names = [quoted or bare for quoted, bare in words]
                if names:
                    yield names[0], names[1:], text[start:match.start()]


def parse_python(text):
    try:
        return ast.parse(text)
    except (SyntaxError, ValueError):
        return None


def imports(tree):
    """(line, module) of every import, also of __import__("x") and importlib.import_module("x")."""
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                yield node.lineno, alias.name
        elif isinstance(node, ast.ImportFrom) and node.level == 0:
            yield node.lineno, node.module or ""
        elif isinstance(node, ast.Call) and node.args and isinstance(node.args[0], ast.Constant):
            name = node.func.attr if isinstance(node.func, ast.Attribute) else getattr(node.func, "id", "")
            if name in ("__import__", "import_module") and isinstance(node.args[0].value, str):
                yield node.lineno, node.args[0].value


def code_strings(tree):
    """(line, value) of the string constants of a module, without docstrings."""
    documentation = {
        id(node.value) for node in ast.walk(tree)
        if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant)
    }
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in documentation:
            yield node.lineno, node.value


def notebook_code(text):
    try:
        cells = json.loads(text).get("cells", [])
        return "\n".join("".join(c.get("source", [])) for c in cells if c.get("cell_type") == "code")
    except (ValueError, AttributeError):
        return text


# Guard: pickle

PICKLE_SUFFIXES = (".pkl", ".pickle", ".pk", ".joblib", ".dill", ".pt", ".pth", ".ckpt")
PICKLE_MODULES = {"pickle", "cPickle", "_pickle", "cloudpickle", "dill", "joblib", "shelve"}
PICKLE_IMPORT = re.compile(r"\b(?:import|from)\s+(?:c?[pP]ickle|_pickle|cloudpickle|dill|joblib|shelve)\b")


def _head(data):
    """First bytes behind a compression that joblib uses, or the data itself."""
    for magic, make in (
        (b"\x1f\x8b", lambda: zlib.decompressobj(31)), (b"\x78", zlib.decompressobj),
        (b"BZh", bz2.BZ2Decompressor), (b"\xfd7zXZ", lzma.LZMADecompressor),
    ):
        if data.startswith(magic):
            try:
                return make().decompress(data[:4096])[:64]
            except (zlib.error, OSError, lzma.LZMAError, EOFError):
                return data
    return data


def _is_text_pickle(data):
    """Protocols 0 and 1 have no magic bytes: the whole file has to read as opcodes up to the final STOP."""
    body = data.rstrip()
    try:
        operations = list(pickletools.genops(body))
    except Exception:  # pickletools raises many types on data that is no pickle
        return False
    return len(operations) >= 3 and operations[-1][2] == len(body) - 1


def is_pickle(data):
    head = _head(data)
    if len(head) > 1 and head[0] == 0x80 and 2 <= head[1] <= 5:
        return True
    if data.startswith(b"\x93NUMPY"):
        return bool(re.search(rb"'descr':[^\n]*O[48]?'", data[:512]))
    if data.startswith(b"PK\x03\x04"):
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as archive:
                return any(n.endswith(PICKLE_SUFFIXES) or is_pickle(archive.read(n)) for n in archive.namelist())
        except (zipfile.BadZipFile, RuntimeError, NotImplementedError):
            return False
    return _is_text_pickle(data)


def _loads_pickle(tree):
    for line, module in imports(tree):
        if module.split(".")[0] in PICKLE_MODULES:
            yield line, f"imports {module}"
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        if any(k.arg == "allow_pickle" and not (isinstance(k.value, ast.Constant) and k.value.value is False)
               for k in node.keywords):
            yield node.lineno, "calls with allow_pickle"
        if isinstance(node.func, ast.Attribute):
            owner = getattr(node.func.value, "id", "")
            if node.func.attr == "read_pickle" or (owner, node.func.attr) == ("torch", "load"):
                yield node.lineno, f"calls {node.func.attr} of a pickle format"


def guard_pickle(repo):
    findings = []
    for name in repo.files:
        if name.lower().endswith(PICKLE_SUFFIXES):
            findings.append(f"{name}: file name of a pickle format")
        elif is_pickle(repo.bytes(name)):
            findings.append(f"{name}: content is a pickle")
    for name in repo.named(".py", ".sh", ".yml", ".yaml", ".ipynb"):
        text = notebook_code(repo.text(name)) if name.endswith(".ipynb") else repo.text(name)
        tree = parse_python(text) if name.endswith((".py", ".ipynb")) else None
        if tree is not None:
            findings += [f"{name}:{line}: {what}" for line, what in _loads_pickle(tree)]
        elif PICKLE_IMPORT.search(strip_hash_comments(text)):
            findings.append(f"{name}: imports a pickle module")
    return findings


# Guard: resources

BANNED_RESOURCES = [
    (r"aws_nat_gateway", "NAT gateway"),
    (r"aws_(opensearch|elasticsearch)\w*", "OpenSearch"),
    (r"aws_sagemaker_mlflow_tracking_server", "MLflow tracking server"),
    (r"aws_kms_(key|external_key|replica_key|replica_external_key)", "customer KMS key"),
    (r"aws(cc)?_appconfig_\w*experiment\w*", "AppConfig experiment"),
    (r"aws(cc)?_sagemaker_(training_job|hyper_parameter_tuning_job|auto_ml_job\w*)", "SageMaker training"),
    (r"aws_bedrock_inference_profile", "inference profile"),
    # Not in stack A5, but CLAUDE.md bans anything billed by the hour.
    (r"aws_(instance|spot_instance_request|spot_fleet_request|autoscaling_group|lb|alb|elb|eip"
     r"|db_instance|rds_cluster|rds_cluster_instance|redshift_cluster|elasticache_\w*(cluster|group)"
     r"|msk_cluster|eks_cluster|ec2_transit_gateway|vpn_connection|sagemaker_notebook_instance"
     r"|bedrock_provisioned_model_throughput|lambda_provisioned_concurrency_config)", "billed by the hour"),
]
BANNED_CALL = re.compile(
    r"create[-_]?(?:nat[-_]?gateway|training[-_]?job|hyper[-_]?parameter[-_]?tuning[-_]?job"
    r"|auto[-_]?ml[-_]?job(?:[-_]?v2)?|mlflow[-_]?tracking[-_]?server|inference[-_]?profile)(?![a-z])", re.I)
BANNED_STATE = re.compile(
    r"states:::(?:aws-sdk:)?sagemaker:create(?:TrainingJob|HyperParameterTuningJob|AutoMLJob)", re.I)


def resource_finding(kind, body):
    """What is wrong with one Terraform resource, or None. `body` is HCL text."""
    for pattern, reason in BANNED_RESOURCES:
        if re.fullmatch(pattern, kind):
            return reason
    if kind == "aws_vpc_endpoint":
        declared = re.search(r'"?vpc_endpoint_type"?\s*[=:]\s*("?[^\n,}]+)', body)
        if declared and declared[1].strip().strip('"') != "Gateway":
            return "VPC endpoint whose type is not the literal Gateway"
    if kind == "aws_sagemaker_endpoint_configuration":
        if "serverless_config" not in body or re.search(r"\b(instance_type|initial_instance_count)\b", body):
            return "SageMaker endpoint with instances"
    if kind == "aws_lambda_function" and re.search(r'"?\bsnap_start\b"?\s*[:={]', body):
        if not re.search(r'"?apply_on"?\s*[=:]\s*"None"', body):
            return "SnapStart"
    return None


def yaml_values(node, key):
    """Every value under the given key, at any depth."""
    if isinstance(node, dict):
        for k, v in node.items():
            if k == key:
                yield v
            yield from yaml_values(v, key)
    elif isinstance(node, list):
        for item in node:
            yield from yaml_values(item, key)


def load_yaml(text):
    try:
        return list(yaml.safe_load_all(text))
    except yaml.YAMLError:
        return None


def guard_resources(repo):
    findings = []
    for name in repo.named(".tf", ".tftest.hcl"):
        text = strip_hcl_comments(repo.text(name))
        blocks = list(hcl_blocks(text))
        if len(re.findall(r'(?m)^resource\s+"', text)) > sum(kind == "resource" for kind, _, _ in blocks):
            findings.append(f"{name}: the braces do not match, so a resource could be hidden")
        for kind, labels, body in blocks:
            if kind == "resource" and labels:
                reason = resource_finding(labels[0], body)
                if reason:
                    findings.append(f"{name}: {'.'.join(labels)}: {reason}")
            if kind == "module" and labels and name.endswith(".tf"):
                source = re.search(r'\bsource\s*=\s*"([^"]*)"', body)
                if not source or not source[1].startswith(("./", "../")):
                    findings.append(f"{name}: module {labels[0]}: from outside the repository, guards cannot read it")
    for name in repo.named(".tf.json"):
        resources = json.loads(repo.text(name)).get("resource", {})
        for kind, entries in resources.items():
            for label, body in entries.items():
                reason = resource_finding(kind, json.dumps(body))
                if reason:
                    findings.append(f"{name}: {kind}.{label}: {reason}")
    for name in repo.named(".tf", ".tf.json", ".tftpl", ".json"):
        text = strip_hcl_comments(repo.text(name)) if name.endswith(".tf") else repo.text(name)
        if BANNED_STATE.search(text):
            findings.append(f"{name}: state machine starts SageMaker training")
    for name in repo.named(".py"):
        tree = parse_python(repo.text(name))
        for node in ast.walk(tree) if tree else ():
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
                if BANNED_CALL.fullmatch(node.func.attr):
                    findings.append(f"{name}:{node.lineno}: calls {node.func.attr}")
    for name in repo.named(".sh"):
        for call in BANNED_CALL.findall(strip_hash_comments(repo.text(name))):
            findings.append(f"{name}: calls {call}")
    for name in repo.named(".yml", ".yaml"):
        documents = load_yaml(repo.text(name)) or []
        for script in yaml_values(documents, "run"):
            for call in BANNED_CALL.findall(strip_hash_comments(str(script))):
                findings.append(f"{name}: a run step calls {call}")
        for operation in yaml_values(documents, "operation"):
            if BANNED_CALL.fullmatch(str(operation)):
                findings.append(f"{name}: operation {operation}")
    return findings


# Guard: models

PROVIDERS = ("amazon|anthropic|meta|mistral|cohere|ai21|deepseek|openai|qwen|writer|twelvelabs|stability|google"
             "|nvidia|minimax|moonshot|moonshotai|zai|luma")
CROSS_REGION = re.compile(
    rf"(?<![\w.-])(?:eu|us|us-gov|apac|jp|au|ca|sa|me|af|global)\.(?:{PROVIDERS})\.(?:\*|[a-z0-9]+-[a-z0-9*])")


def guard_models(repo):
    """No model or profile ID with a regional or global prefix in code, configuration or data."""
    findings = []
    for name in repo.named(".py"):
        tree = parse_python(repo.text(name))
        if tree is None:
            strings = [(1, repo.text(name))]
        else:
            strings = code_strings(tree)
        findings += [f"{name}:{line}: cross-Region model ID" for line, s in strings if CROSS_REGION.search(s)]
    for name in repo.named(".sh", ".yml", ".yaml", ".json", ".ndjson", ".tf", ".hcl", ".tftpl", ".toml", ".ipynb",
                           ".example"):
        text = repo.text(name)
        if name.endswith((".sh", ".yml", ".yaml", ".toml", ".example")):
            text = strip_hash_comments(text)
        elif name.endswith((".tf", ".hcl")):
            text = strip_hcl_comments(text)
        if CROSS_REGION.search(text):
            findings.append(f"{name}: cross-Region model ID")
    return findings


# Guard: queue

# Every live model call goes through evalqueue, which holds the lease, the call cap and the rate. The probe is the
# one other caller; it is run by the owner. Tests use stub clients.
QUEUE_CALLERS = ("brief-16/evalqueue/", "brief-16/tools/probe_ds.py")
MODEL_METHODS = {"converse", "converse_stream", "invoke_model", "invoke_model_with_response_stream"}
MODEL_CLI = re.compile(r"(?:^|[\s;&|(`])aws(?:\.exe)?\s[^\n#]*\bbedrock-runtime\b", re.M)


def _model_call_lines(tree):
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Attribute):
            continue
        first = node.args[0] if node.args else None
        client = node.func.attr == "client" and isinstance(first, ast.Constant) and first.value == "bedrock-runtime"
        if client or node.func.attr in MODEL_METHODS:
            yield node.lineno


def guard_queue(repo):
    """No model call outside evalqueue."""
    findings = []
    for name in repo.named(".py", ".sh"):
        if name.startswith(QUEUE_CALLERS) or "/tests/" in f"/{name}":
            continue
        if name.endswith(".sh"):
            if MODEL_CLI.search(strip_hash_comments(repo.text(name))):
                findings.append(f"{name}: model call outside evalqueue")
            continue
        tree = parse_python(repo.text(name))
        if tree is not None:
            findings += [f"{name}:{line}: model call outside evalqueue" for line in _model_call_lines(tree)]
    return findings


# Guard: permissions

ACTIONS = {
    "actions/checkout": "3d3c42e5aac5ba805825da76410c181273ba90b1",
    "actions/setup-python": "6d4fd22b20465ccc0f7354476588e8df7c9ca0e0",
    "hashicorp/setup-terraform": "dfe3c3f87815947d99a8997f908cb6525fc44e9e",
    "actions/attest": "1e69f48acb82d1966a394da916b4c1698aa569d6",
}
SECRETS = re.compile(r"\$\{\{[^}]*\bsecrets\b", re.S)
# Setting or using a variable. A check that it is absent, such as [ -z "${AWS_PROFILE:-}" ], is no use.
AWS_NAME = re.compile(r"\b(AWS_[A-Z][A-Z_]*)=|\$(AWS_[A-Z][A-Z_]*)|\$\{(AWS_[A-Z][A-Z_]*)\b(?!:?-\}|:?\+)")
AWS_CALL = re.compile(r"(?m)(?:^|[\s;&|(`])aws(?:\.exe)?\s+(?:--?[a-z]|[a-z0-9-]+\s+[a-z])")
BOTO = re.compile(r"\b(?:boto3|botocore)\b")
BOTO_USE = re.compile(r"\b(?:import|from)\s+(?:boto3|botocore)\b|\binstall\b[^\n;&|]*\b(?:boto3|botocore)\b")
ADR_ROW = re.compile(r"^\|\s*`([\w-]+\.yml)`\s*\|\s*`([\w-]+)`\s*\|", re.M)


def oidc_jobs(adr_text):
    """The (workflow, job) pairs that the ADR names in its table."""
    return set(ADR_ROW.findall(adr_text))


def wants_token(permissions):
    if isinstance(permissions, str):
        return permissions == "write-all"
    return isinstance(permissions, dict) and permissions.get("id-token") == "write"


def as_list(value):
    return value if isinstance(value, list) else [] if value is None else [value]


def script_findings(text):
    """AWS in the text of a script that must run without it."""
    text = strip_hash_comments(text)
    text = text.replace("\\\n", " ")
    found = [f"uses the variable {v}" for v in sorted({"".join(m) for m in AWS_NAME.findall(text)})]
    if BOTO_USE.search(text):
        found.append("installs or imports boto3")
    if "requirements-live" in text:
        found.append("installs the live requirements")
    if AWS_CALL.search(text):
        found.append("calls the AWS CLI")
    return found


def _any_job(where, job, permitted):
    if wants_token(job.get("permissions")) and not permitted:
        yield f"{where}: id-token: write, but {ADR} does not name the job"
    if "uses" in job:
        yield f"{where}: calls a reusable workflow, which the guards cannot follow"
        return
    if job.get("runs-on") != "ubuntu-24.04":
        yield f"{where}: runs-on is not ubuntu-24.04"
    if "timeout-minutes" not in job:
        yield f"{where}: no timeout-minutes"
    for step in job.get("steps") or []:
        action, _, commit = str(step.get("uses", "")).partition("@")
        if action and ACTIONS.get(action) != commit:
            yield f"{where}: action {action} is not on the list of docs/lab-settings.md with its commit"
        if action == "actions/checkout" and (step.get("with") or {}).get("persist-credentials") is not False:
            yield f"{where}: checkout keeps its credentials"


def _offline_job(where, job):
    if job.get("environment"):
        yield f"{where}: names an environment"
    if SECRETS.search(json.dumps(job)) or job.get("secrets"):
        yield f"{where}: reads a secret"
    for env in yaml_values(job, "env"):
        for name in env if isinstance(env, dict) else ():
            if str(name).startswith("AWS_"):
                yield f"{where}: sets {name}"
    for step in job.get("steps") or []:
        for problem in script_findings(str(step.get("run", ""))):
            yield f"{where}: a run step {problem}"


def _ci_shape(workflow, triggers, jobs):
    """The summary job `ci` is the only required check, so everything has to reach it."""
    for event, options in triggers.items():
        if isinstance(options, dict) and {"paths", "paths-ignore"} & set(options):
            yield f"{CI}: path filter on {event}"
    if "ci" not in jobs:
        yield f"{CI}: no job ci"
        return
    summary = jobs["ci"]
    if str(summary.get("if", "")).replace("${{", "").replace("}}", "").strip() != "always()":
        yield f"{CI}: the job ci does not run always"
    needs = set(as_list(summary.get("needs")))
    if "heavy" in needs:
        yield f"{CI}: the job ci waits for heavy"
    for name in sorted(set(jobs) - needs - {"ci", "heavy"}):
        yield f"{CI}: the job ci does not need {name}"
    for name in sorted(needs & set(jobs)):
        job = jobs[name]
        if "strategy" in job:
            yield f"{CI}: {name} has a matrix"
        if "if" in job:
            yield f"{CI}: {name} has a condition and could be skipped"
        steps = job.get("steps") or []
        if job.get("continue-on-error") or any(step.get("continue-on-error") for step in steps):
            yield f"{CI}: {name} goes on after an error"
    for number in BRIEFS:
        runs = "\n".join(str(s.get("run", "")) for s in (jobs.get(f"brief-{number}") or {}).get("steps") or [])
        if f"brief_job.py {number}" not in runs:
            yield f"{CI}: no job brief-{number} that runs brief_job.py {number}"


def offline_scripts(repo):
    return [f for f in repo.files if re.fullmatch(r"brief-\d\d/ci/[^/]+\.sh", f)]


def guard_permissions(repo):
    findings = []
    allowed = oidc_jobs(repo.text(ADR)) if ADR in repo.files else set()
    for path in [f for f in repo.named(".yml", ".yaml") if f.startswith(WORKFLOWS)]:
        name = path[len(WORKFLOWS):]
        workflow = (load_yaml(repo.text(path)) or [None])[0]
        if not isinstance(workflow, dict) or not isinstance(workflow.get("jobs"), dict):
            findings.append(f"{path}: not a workflow")
            continue
        # YAML 1.1 reads the key `on` as true.
        triggers = workflow.get("on", workflow.get(True))
        triggers = triggers if isinstance(triggers, dict) else {t: None for t in as_list(triggers)}
        if "pull_request_target" in triggers:
            findings.append(f"{path}: pull_request_target runs code of a fork with the rights of the repository")
        if workflow.get("permissions") != {"contents": "read"}:
            findings.append(f"{path}: top-level permissions are not contents: read")
        for job_id, job in workflow["jobs"].items():
            findings += _any_job(f"{path}: {job_id}", job, (name, job_id) in allowed and path != CI)
            if path == CI:
                findings += _offline_job(f"{path}: {job_id}", job)
        if path == CI:
            if any(str(n).startswith("AWS_") for n in workflow.get("env") or {}) or SECRETS.search(
                    json.dumps(workflow.get("env") or {})):
                findings.append(f"{path}: AWS variable or secret for the whole workflow")
            findings += _ci_shape(workflow, triggers, workflow["jobs"])
    if CI not in repo.files:
        findings.append(f"{CI}: missing")

    for path in offline_scripts(repo):
        text = repo.text(path)
        findings += [f"{path}: {problem}" for problem in script_findings(text)]
        folder = path.split("/")[0]
        for wanted in re.findall(r"(?:-r|--requirement)[ =]?[\"']?([\w./-]+)", strip_hash_comments(text)):
            for candidate in {f"{folder}/{wanted}", wanted.removeprefix("../")} & set(repo.files):
                if BOTO.search(strip_hash_comments(repo.text(candidate))):
                    findings.append(f"{path}: installs boto3 from {candidate}")
    for path in repo.files:
        if re.fullmatch(r"brief-\d\d/requirements\.txt", path):  # installed by ci.yml
            if BOTO.search(strip_hash_comments(repo.text(path))):
                findings.append(f"{path}: holds boto3, but ci.yml installs this file")
        if re.fullmatch(r"brief-\d\d/(?:ci|tests)/.*\.py", path):
            tree = parse_python(repo.text(path))
            findings += [f"{path}:{line}: imports {module}" for line, module in (imports(tree) if tree else ())
                         if module.split(".")[0] in ("boto3", "botocore")]
    return findings


# Guard: data

SHAPES = [
    (r"brief-\d\d/results/[^/]+\.ndjson", "eval-result-v1"),
    (r"brief-\d\d/handover/predictions[\w-]*\.ndjson", "predictions-v1"),
    (r"brief-\d\d/handover/inference-log[\w-]*\.ndjson", "inference-log-v1"),
]
TASKSET = re.compile(r"(brief-\d\d/fixtures/labsim/v\d+/([^/]+))/manifest\.json")
# The rows of stream-v1 never enter Git (ds-interfaces-v1.md, section 4); Brief 19 rebuilds them.
NOT_IN_GIT = {"stream-v1": ("data/*",)}


def pins(node):
    """Every (task set, hash) that stands in one mapping. A TO_FILL is no pin yet: no live run starts with one."""
    if isinstance(node, dict):
        digest = node.get("taskset_sha256", node.get("sha256"))
        if isinstance(node.get("taskset_id"), str) and digest is not None and not str(digest).startswith("TO_FILL"):
            yield node["taskset_id"], str(digest)
        for value in node.values():
            yield from pins(value)
    elif isinstance(node, list):
        for value in node:
            yield from pins(value)


def shape_errors(repo, name, schema_name):
    import jsonschema

    schema = json.loads(repo.text(f"brief-16/contracts/{schema_name}.schema.json"))
    validator = jsonschema.Draft202012Validator(schema)
    for number, line in enumerate(repo.text(name).splitlines(), 1):
        try:
            problem = next(iter(validator.iter_errors(json.loads(line))), None)
        except ValueError:
            yield f"{name}:{number}: not JSON"
            continue
        if problem is not None:
            yield f"{name}:{number}: {schema_name}: wrong at {problem.json_path} ({problem.validator})"


def leaks(repo, folder):
    """Leak test over one frozen set: nothing that a system may read tells the label."""
    labsim_leak = _labsim("leak")
    labels_name = f"{folder}/labels.ndjson"
    task_names = [f for f in (f"{folder}/tasks.ndjson", f"{folder}/tasks.holdout.ndjson") if f in repo.files]
    if labels_name not in repo.files or f"{folder}/tasks.ndjson" not in repo.files:
        return
    labels = [json.loads(line) for line in repo.text(labels_name).splitlines()]
    label_fields = set().union(*labels) - {"task_id"}
    shared = set()
    for name in task_names:
        tasks = [json.loads(line) for line in repo.text(name).splitlines()]
        shared = label_fields & set().union(*tasks)
        if shared:
            yield f"{name}: holds label fields: {', '.join(sorted(shared))}"
        if any(labsim_leak.names_a_class(v) for t in tasks for v in t.values() if isinstance(v, str)):
            yield f"{name}: a text names a class"
    for name in repo.files:
        if name.startswith(folder + "/") and labsim_leak.names_a_class(name[len(folder):]):
            yield f"{name}: the file name names a class"
    family = json.loads(repo.text(f"{folder}/manifest.json")).get("family")
    if family == "triage" and not shared:
        tasks = [json.loads(line) for line in repo.text(f"{folder}/tasks.ndjson").splitlines()]
        yield from (f"{folder}: depends on the class: {f}" for f in labsim_leak.leak_findings(tasks, labels))


def _labsim(module):
    import importlib

    package = str(Path(__file__).resolve().parents[1])
    if package not in sys.path:
        sys.path.insert(0, package)
    return importlib.import_module(f"labsim.{module}")


def guard_data(repo):
    findings = []
    frozen = {}
    for name in repo.files:
        if re.search(r"labels\.holdout|holdout[-_.]?labels", Path(name).name):
            findings.append(f"{name}: holdout labels never enter Git")
        match = TASKSET.fullmatch(name)
        if match:
            folder, taskset_id = match.groups()
            errors = _labsim("core").validate_taskset(repo.root / folder, NOT_IN_GIT.get(taskset_id, ()))
            findings += [f"{folder}: {e}" for e in errors]
            manifest = json.loads(repo.text(name))
            if manifest.get("taskset_id") != taskset_id:
                findings.append(f"{folder}: the folder and taskset_id differ")
            frozen[taskset_id] = manifest.get("taskset_sha256")
            if not errors:
                findings += leaks(repo, folder)
            brief = folder.split("/")[0]
            if not any(re.search(r"def test_\w*leak", repo.text(f)) for f in repo.named(".py")
                       if f.startswith(brief + "/")):
                findings.append(f"{folder}: {brief} has a frozen task set but no leak test")
        for pattern, schema_name in SHAPES:
            if re.fullmatch(pattern, name):
                findings += shape_errors(repo, name, schema_name)
    for name in repo.named(".json", ".yaml", ".yml"):
        if not name.startswith("brief-") or "/contracts/" in name:
            continue
        text = repo.text(name)
        if "taskset_id" not in text:
            continue
        for taskset_id, digest in pins(load_yaml(text) or []):
            if taskset_id in frozen and digest != frozen[taskset_id]:
                findings.append(f"{name}: pins another hash of {taskset_id}")
    return findings


GUARDS = {
    "pickle": guard_pickle,
    "resources": guard_resources,
    "models": guard_models,
    "queue": guard_queue,
    "permissions": guard_permissions,
    "data": guard_data,
}


def main(argv):
    unknown = set(argv) - set(GUARDS)
    if unknown:
        print(f"unknown guard: {', '.join(sorted(unknown))}; known: {', '.join(GUARDS)}", file=sys.stderr)
        return 2
    root = Path(__file__).resolve().parents[2]
    repo = Repo(root, repo_files(root))
    failed = False
    for name in argv or GUARDS:
        findings = GUARDS[name](repo)
        print(f"{name}: {len(findings)} findings in {len(repo.files)} files")
        for finding in findings:
            print(f"  {finding}")
        failed = failed or bool(findings)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
