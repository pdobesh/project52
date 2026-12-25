"""The two function packages: the same bytes twice, exactly the listed files, labels only where they belong."""
import json
import os
import re
import shutil
import subprocess
import sys
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
REPO = ROOT.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from b18_audit import cusum, handler, streams  # noqa: E402

SCRIPT = ROOT / "tools" / "build_package.sh"
STACK = ROOT / "infra" / "18-decide"
CONTENT = {
    "rl-ds-decide": {
        "b18_certify/__init__.py", "b18_certify/score.py", "b18_decide/__init__.py", "b18_decide/canon.py",
        "b18_decide/core.py", "b18_decide/handler.py", "policy/policy-v1.json",
    },
    "rl-ds-audit": {
        "b18_audit/__init__.py", "b18_audit/cusum.py", "b18_audit/handler.py", "b18_audit/streams.py",
        "b18_audit/audit-labels.ndjson",
    },
}
NEEDED = [REPO / "brief-16/ops/packages.py", REPO / "brief-16/fixtures/labsim/v1/triage-v1/SHA256SUMS"]


def build(out, repo=REPO):
    return subprocess.run([shutil.which("bash"), (repo / "brief-18/tools/build_package.sh").as_posix(), out.as_posix()],
                          env={**os.environ, "PYTHON": Path(sys.executable).as_posix()},
                          capture_output=True, text=True, timeout=900, check=False)


@pytest.fixture(scope="module")
def zips(tmp_path_factory):
    if not shutil.which("bash") or not all(path.is_file() for path in NEEDED):
        pytest.skip("needs bash, brief-16/ops/packages.py and the frozen task set")
    folders = [tmp_path_factory.mktemp(name) for name in ("first", "second")]
    with ThreadPoolExecutor(len(folders)) as pool:  # two independent builds, at the same time
        for done in pool.map(build, folders):
            assert done.returncode == 0, done.stderr
    return folders


def test_two_builds_give_the_same_bytes(zips):
    first, second = ({p.stem: p.read_bytes() for p in folder.iterdir()} for folder in zips)
    assert first.keys() == CONTENT.keys() and first == second


@pytest.mark.parametrize("name", CONTENT)
def test_a_package_holds_exactly_the_listed_files(zips, name):
    with zipfile.ZipFile(zips[0] / f"{name}.zip") as archive:
        assert set(archive.namelist()) == CONTENT[name]
        for path in archive.namelist():
            if (ROOT / path).is_file():
                assert archive.read(path) == (ROOT / path).read_bytes(), path


def test_each_package_starts_without_anything_else(zips, tmp_path):
    """The handler named in Terraform imports from the zip alone, without boto3, numpy or our checkout."""
    handlers = dict(re.findall(r'"(rl-ds-\w+)" = \{\s+handler = "([\w.]+)\.handler"',
                               (STACK / "functions.tf").read_text(encoding="utf-8")))
    assert handlers.keys() == CONTENT.keys()
    for name, module in handlers.items():
        code = (f"import sys, importlib; sys.path.insert(0, {(zips[0] / (name + '.zip')).as_posix()!r}); "
                f"assert callable(importlib.import_module({module!r}).handler)")
        subprocess.run([sys.executable, "-I", "-S", "-c", code], cwd=tmp_path, check=True, timeout=60)


def test_the_audit_labels_cover_all_streams(zips, tmp_path):
    with zipfile.ZipFile(zips[0] / "rl-ds-audit.zip") as archive:
        archive.extract("b18_audit/audit-labels.ndjson", tmp_path)
    index = handler.load_labels(tmp_path / "b18_audit/audit-labels.ndjson")
    assert len(index) == 2 * streams.STREAMS_PER_KIND
    # About half of the 1,000 positions of each stream: 5 standard deviations are 79.
    assert all(421 <= len(rows) <= 579 and max(rows) <= streams.LENGTH for rows in index.values())


def test_the_build_refuses_a_changed_task_set(zips, tmp_path):
    for path in ("brief-18/tools", "brief-18/policy", "brief-18/b18_audit", "brief-18/b18_certify",
                 "brief-18/b18_decide", "brief-16/fixtures/labsim/v1/triage-v1"):
        shutil.copytree(REPO / path, tmp_path / path)
    labels = tmp_path / "brief-16/fixtures/labsim/v1/triage-v1/labels.ndjson"
    labels.write_bytes(labels.read_bytes() + b"\n")
    done = build(tmp_path / "out", tmp_path)
    assert done.returncode != 0 and "labels.ndjson differs from SHA256SUMS" in done.stderr
    assert not list((tmp_path / "out").iterdir())


def test_the_script_names_no_label_file_in_the_list_of_the_decision_function():
    text = SCRIPT.read_text(encoding="utf-8")
    block = re.search(r"copy rl-ds-decide \\\n(.*?)\ncopy", text, re.DOTALL)[1]
    assert set(re.findall(r"[\w/.-]+\.(?:py|json)", block)) == CONTENT["rl-ds-decide"]


def test_the_alarm_has_the_limit_of_the_chart_and_the_metric_of_the_function():
    text = (STACK / "tables.tf").read_text(encoding="utf-8")
    assert float(re.search(r"threshold\s+= (\S+)", text)[1]) == cusum.Cusum().h
    assert re.search(r'metric_name\s+= "(\w+)"', text)[1] == handler.METRIC
    assert re.search(r'namespace\s+= "([\w/]+)"', text)[1] == handler.NAMESPACE


def test_the_function_stops_before_its_timeout():
    text = (STACK / "functions.tf").read_text(encoding="utf-8")
    timeouts = [int(value) for value in re.findall(r"timeout = (\d+)", text)]
    assert timeouts == [10, 50] and handler.BUDGET_S < 50 < 60


def test_the_golden_policy_is_valid_json():
    policy = json.loads((STACK / "tests/golden/holdout-bucket-policy.json").read_text(encoding="utf-8"))
    assert {item["Effect"] for item in policy["Statement"]} == {"Deny"}


# teardown.sh and check_leftovers.py: always with a fake CLI, never with AWS.

ACCOUNT = "9" * 12
FAKE_CLI = r"""#!/usr/bin/env bash
# "objects" holds one line per version: kind, version ID, key.
here="${BASH_SOURCE[0]%/*}"  # only builtins: a new process costs seconds on a busy Windows machine
echo "$*" >> "$here/calls"
case "$1 $2" in
  "sts get-caller-identity") printf '%s\r\n' "$FAKE_ACCOUNT" ;;
  "s3api list-object-versions")
    [[ "$*" == *"$FAKE_DENY[]"* ]] && { echo "An error occurred (AccessDenied) for $FAKE_ACCOUNT" >&2; exit 254; }
    kind=Versions; [[ "$*" == *"DeleteMarkers[]"* ]] && kind=DeleteMarkers
    rows=""
    while IFS= read -r line; do
      [[ "$line" == "$kind"* ]] && rows+="${rows:+$'\n'}${line#*$'\t'}"
    done < "$here/objects"
    printf '%s\r\n' "${rows:-None}" ;;
  "s3api delete-object")
    rest=""
    while IFS= read -r line; do
      [[ "$line" == *$'\t'"$8"$'\t'"$6"* ]] || rest+="$line"$'\n'
    done < "$here/objects"
    printf '%s' "$rest" > "$here/objects" ;;
  *) exit 99 ;;
esac
"""


def teardown(folder, *arguments, answer="", evidence=True, deny="nothing"):
    """Run a copy of the script in its own tree; returns the result and the calls of the CLI."""
    script = folder / "brief-18/tools/teardown.sh"
    script.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy(ROOT / "tools/teardown.sh", script)
    if evidence:
        (folder / "brief-18/results").mkdir(exist_ok=True)
        (folder / "brief-18/results/holdout-score-v1.json").write_text("{}")
    cli = folder / "aws"
    cli.write_text(FAKE_CLI, encoding="utf-8", newline="\n")
    cli.chmod(0o755)
    objects = "Versions\tv1\tlabels.ndjson\nVersions\tv2\tlabels.ndjson\nDeleteMarkers\tm1\told name.ndjson\n"
    (folder / "objects").write_text(objects, newline="\n")
    (folder / "calls").write_text("")
    env = {**os.environ, "AWS_CLI": cli.as_posix(), "FAKE_ACCOUNT": ACCOUNT, "FAKE_DENY": deny}
    done = subprocess.run([shutil.which("bash"), script.as_posix(), *arguments], input=answer, env=env,
                          capture_output=True, text=True, timeout=300, check=False)
    assert ACCOUNT not in done.stdout + done.stderr
    return done, (folder / "calls").read_text().splitlines()


needs_bash = pytest.mark.skipif(not shutil.which("bash"), reason="needs bash")
DELETE = ("--delete-all-versions-of", "holdout")


@needs_bash
def test_the_teardown_only_counts_by_default(tmp_path):
    done, calls = teardown(tmp_path)
    assert done.returncode == 0 and "2 versions, 1 delete markers" in done.stdout
    assert calls and not any("delete-object" in call for call in calls)


@needs_bash
@pytest.mark.parametrize("arguments, answer, evidence, message", [
    (DELETE, "delete 3\n", False, "save the evidence first"),
    (DELETE, "", True, "not confirmed"),
    (DELETE, "delete 2\n", True, "not confirmed"),
    (("--delete-all-versions-of", "runs"), "delete 3\n", True, "give nothing"),
])
def test_the_teardown_refuses(tmp_path, arguments, answer, evidence, message):
    done, calls = teardown(tmp_path, *arguments, answer=answer, evidence=evidence)
    assert done.returncode == 1 and message in done.stderr
    assert not any("delete-object" in call for call in calls)


@needs_bash
def test_the_teardown_deletes_every_version_of_this_bucket_only(tmp_path):
    done, calls = teardown(tmp_path, *DELETE, answer="delete 3\n")
    assert done.returncode == 0, done.stderr
    assert (tmp_path / "objects").read_text() == ""
    assert sum("delete-object" in call for call in calls) == 3
    assert all(f"--bucket rl-ds-holdout-{ACCOUNT}-eu-north-1 " in call for call in calls if call.startswith("s3api"))


@needs_bash
@pytest.mark.parametrize("kind", ["Versions", "DeleteMarkers"])
def test_a_refused_list_is_not_an_empty_bucket(tmp_path, kind):
    done, calls = teardown(tmp_path, *DELETE, answer="delete 3\n", deny=kind)
    assert done.returncode != 0 and "(AccessDenied)" in done.stderr
    assert not any("delete-object" in call for call in calls)


def test_the_teardown_starts_no_terraform():
    code = [line for line in (ROOT / "tools/teardown.sh").read_text(encoding="utf-8").splitlines()
            if not line.lstrip().startswith("#")]
    assert not any("terraform" in line for line in code)


def leftovers(code_of, *arguments):
    """Run the check. code_of(arguments) gives None for "found" or the error code of the CLI."""
    from tools import check_leftovers

    def run(command, **_):
        call = command[1:-4]
        if call[0] == "sts":
            return subprocess.CompletedProcess(command, 0, json.dumps({"Account": ACCOUNT}), "")
        code, text = code_of(call), " ".join(call)
        if code:
            return subprocess.CompletedProcess(command, 254, "", f"An error occurred ({code}) for {ACCOUNT}")
        there = not getattr(code_of, "empty", False)
        answer = {}
        if "describe-log-groups" in text:
            # The longer name must not count as a match.
            answer = {"logGroups": [{"logGroupName": call[-1] + ("" if there else "-other")}]}
        elif "describe-alarms" in text:
            answer = {"MetricAlarms": [{}] if there else []}
        return subprocess.CompletedProcess(command, 0, json.dumps(answer), "")

    lines = []
    status = check_leftovers.main(list(arguments), check_leftovers.Aws(run, "fake"), lines.append)
    assert not any(ACCOUNT in line for line in lines)
    return status, lines


def gone(call):
    codes = {"lambda": "ResourceNotFoundException", "events": "ResourceNotFoundException", "ssm": "ParameterNotFound",
             "dynamodb": "ResourceNotFoundException", "s3api": "404"}
    return codes.get(call[0])


gone.empty = True


def there(call):
    return "404" if any("probe-b18" in part for part in call) else None


def test_the_check_finds_everything_before_and_nothing_after():
    assert leftovers(there, "--before")[0] == 0
    assert leftovers(gone)[0] == 0


def test_the_check_reports_a_leftover_and_a_missing_resource():
    status, lines = leftovers(there)
    assert status == 3 and "holdout bucket: found" in lines
    assert leftovers(gone, "--before")[0] == 3


def test_a_refused_call_is_unknown_and_never_gone():
    def refused(call):
        return "AccessDeniedException" if call[0] == "dynamodb" else gone(call)

    refused.empty = True
    status, lines = leftovers(refused)
    assert status == 2 and "table rl-ds-holdout-reads: UNKNOWN (AccessDeniedException)" in lines


def test_the_check_covers_the_named_resources_of_the_stack():
    from tools import check_leftovers

    text = "".join(path.read_text(encoding="utf-8") for path in STACK.glob("*.tf"))
    names = set(re.findall(r'^\s+(?:name|alarm_name)\s+= "(/?rl[/-][/\w-]+)"', text, re.MULTILINE))
    assert len(names) == 5, names
    assert all(any(name in check for check in check_leftovers.STACK) for name in names), names
