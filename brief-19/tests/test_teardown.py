"""teardown.sh against fake `aws`, `gh` and `git`; nothing here reaches AWS, GitHub or a repository."""

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parent.parent / "tools" / "teardown.sh"
BASH = shutil.which("bash")
ACCOUNT = "1" * 4 + "2" * 4 + "3" * 4
RUNS = f"rl-ds-runs-{ACCOUNT}-eu-north-1"

pytestmark = pytest.mark.skipif(sys.platform == "win32" or not BASH, reason="needs bash on Linux (WSL or CI)")

FAKE = r'''
import json, os, sys

name, args = os.path.basename(sys.argv[0]), sys.argv[1:]
with open(os.environ["FAKE_DIR"] + "/state.json", encoding="utf-8") as f:
    state = json.load(f)
with open(os.environ["FAKE_DIR"] + "/calls.ndjson", "a", encoding="utf-8") as f:
    f.write(json.dumps([name] + args) + "\n")


def answer(entry):
    code, text = entry
    (sys.stdout if code == 0 else sys.stderr).write(text)
    sys.exit(code)


if name.startswith("git"):
    answer(state["git_show" if "show" in args else "git_ls"])
if name.startswith("gh"):
    answer(state["gh"])
operation = " ".join(args[:2])
if operation == "s3 cp":
    answer(state["objects"].get(args[2], [1, "An error occurred (NoSuchKey) for " + args[2]]))
prefix = args[args.index("--prefix") + 1] if "--prefix" in args else None
replies = state["aws"]
answer(replies.get(f"{operation} {prefix}", replies.get(operation, [254, "ResourceNotFoundException"])))
'''


def row(run, arm):
    return f'{{"run":{run},"arm":"{arm}"}}'


ROWS = [row(i, "live-equals-offline") for i in range(8)] + [row(8, "switch-off")]


def healthy():
    keys = [f"drill/dr-{i}/result/b19-live.ndjson" for i in range(len(ROWS))]
    return {
        "git_show": [0, "".join(r + "\n" for r in ROWS)],
        "git_ls": [0, "".join(f"validation/evidence/alarm-history-{n}.json\n" for n in ("live", "switch-off"))],
        "gh": [0, "0\n"],
        "objects": {f"s3://{RUNS}/{k}": [0, r + "\r\n"] for k, r in zip(keys, ROWS)},
        "aws": {
            "sts get-caller-identity": [0, ACCOUNT + "\r\n"],
            "s3api list-objects-v2": [0, "\t".join(keys) + "\r\n"],
            "ssm get-parameter": [0, "false\r\n"],
        },
    }


class Run:
    def __init__(self, tmp, state, args):
        bin_dir = tmp / "bin"
        bin_dir.mkdir()
        for name in ("aws", "aws.exe", "gh", "gh.exe", "git"):
            path = bin_dir / name
            path.write_text(f"#!{sys.executable}\n{FAKE}", encoding="utf-8", newline="\n")
            path.chmod(0o755)
        (tmp / "state.json").write_text(json.dumps(state), encoding="utf-8")
        # A fresh environment: no credentials and no Windows directory on PATH.
        env = {"PATH": f"{bin_dir}:/usr/bin:/bin", "HOME": str(tmp), "FAKE_DIR": str(tmp),
               "AWS": str(bin_dir / "aws"), "GH": str(bin_dir / "gh")}
        done = subprocess.run([BASH, str(SCRIPT), *args], env=env, cwd=tmp, capture_output=True,
                              encoding="utf-8", timeout=60)
        self.code, self.out, self.err = done.returncode, done.stdout, done.stderr
        log = tmp / "calls.ndjson"
        self.calls = [json.loads(x) for x in log.read_text("utf-8").splitlines()] if log.exists() else []


@pytest.fixture
def run(tmp_path):
    return lambda state, *args: Run(tmp_path, state, args)


READS = {
    "before": {("aws", "sts", "get-caller-identity"), ("aws", "s3api", "list-objects-v2"), ("aws", "s3", "cp"),
               ("aws", "ssm", "get-parameter"), ("gh", "run", "list")},
    "after": {("aws", "sts", "get-caller-identity"), ("aws", "lambda", "list-versions-by-function"),
              ("aws", "lambda", "get-function"), ("aws", "events", "describe-rule"),
              ("aws", "cloudwatch", "describe-alarms"), ("aws", "cloudwatch", "describe-anomaly-detectors"),
              ("aws", "ssm", "get-parameter"), ("aws", "logs", "describe-log-groups"),
              ("aws", "s3api", "list-object-versions")},
}


def assert_reads_only(calls, mode):
    for call in calls:
        if call[0] == "git":
            assert call[3] in ("show", "ls-tree"), call
            continue
        assert tuple(call[:3]) in READS[mode], call
        if call[1:3] == ["s3", "cp"]:
            # A download to stdout: the source is the bucket, the target is never one.
            assert call[3].startswith("s3://") and call[4] == "-", call


def test_before_passes_and_only_reads(run):
    result = run(healthy(), "before")
    assert result.code == 0, result.out + result.err
    assert "before: all checks passed." in result.out and "FAIL" not in result.out
    assert_reads_only(result.calls, "before")
    assert sum(c[1:3] == ["s3", "cp"] for c in result.calls) == 9
    assert ACCOUNT not in result.out + result.err


def only_rows(rows):
    return lambda s: s.update(git_show=[0, "".join(r + "\n" for r in rows)])


def set_aws(operation, reply):
    return lambda s: s["aws"].update({operation: reply})


def first_object(reply):
    return lambda s: s["objects"].update({next(iter(s["objects"])): reply})


def evidence(present):
    return lambda s: s.update(git_ls=[0, f"validation/evidence/alarm-history-{present}.json\n"])


DENIED = [254, f"An error occurred (AccessDenied): arn:aws:iam::{ACCOUNT}:role/x on {RUNS}\n"]

FAULTS = {
    "eight_rows": (only_rows(ROWS[1:]), "7 of at least 8"),
    "no_switch_off_row": (only_rows(ROWS[:8] + [ROWS[0]]), "0 of at least 1"),
    "no_committed_rows": (lambda s: s.update(git_show=[128, "fatal\n"]), "0 of at least 8"),
    "row_differs": (first_object([0, row(99, "live-equals-offline") + "\n"]), "1 committed rows differ"),
    "source_unreadable": (first_object(DENIED), "a source object is not readable"),
    "no_source_objects": (set_aws("s3api list-objects-v2", [0, "None\n"]), "under drill/"),
    "source_list_denied": (set_aws("s3api list-objects-v2", DENIED), "under drill/"),
    "no_live_history": (evidence("switch-off"), "alarm-history-live.json is not committed"),
    "no_switch_off_history": (evidence("live"), "alarm-history-switch-off.json is not committed"),
    "switch_true": (set_aws("ssm get-parameter", [0, "true\n"]), "the switch is not false"),
    "switch_unreadable": (set_aws("ssm get-parameter", DENIED), "the switch is not readable"),
    "workflow_running": (lambda s: s.update(gh=[0, "1\n"]), "drift-drills.yml is running"),
    "workflow_unreadable": (lambda s: s.update(gh=[1, f"HTTP 403 {ACCOUNT}\n"]), "are not readable"),
}


@pytest.mark.parametrize("fault", FAULTS)
def test_before_fails_on_a_planted_fault(run, fault):
    plant, message = FAULTS[fault]
    state = healthy()
    plant(state)
    result = run(state, "before")
    assert result.code == 1, result.out + result.err
    assert any(line.startswith("FAIL: ") and message in line for line in result.out.splitlines()), result.out
    assert "all checks passed" not in result.out
    assert ACCOUNT not in result.out + result.err
    assert_reads_only(result.calls, "before")


def test_after_issues_only_reads(run):
    result = run(healthy(), "after")
    assert result.code == 0, result.out + result.err
    assert_reads_only(result.calls, "after")
    assert sum(c[1:3] == ["s3api", "list-object-versions"] for c in result.calls) == 7
    assert "function rl-ds-monitor: nenalezeno" in result.out
    assert ACCOUNT not in result.out + result.err


def test_after_masks_the_account_in_replies_and_errors(run):
    state = healthy()
    state["aws"].update({
        "lambda get-function": [0, f"arn:aws:lambda:eu-north-1:{ACCOUNT}:function:x\n"],
        "s3api list-object-versions drill/": [0, "3\t120\n"],
        "logs describe-log-groups": [0, f"{ACCOUNT}\n"],
        "events describe-rule": DENIED,
        "cloudwatch describe-alarms": [254, f"Throttling for {ACCOUNT}\n"],
    })
    result = run(state, "after")
    assert result.code == 0, result.out + result.err
    assert "<ACCT>" in result.out and ACCOUNT not in result.out + result.err
    # A denied or failed read is never reported as gone.
    assert "rule rl-ds-monitor: neověřeno AccessDenied" in result.out
    assert "alarms rl-ds-monitor-*: nenalezeno" not in result.out
    assert "drill/ versions, count and bytes: found 3 120" in result.out


def test_after_adds_up_the_pages_of_a_count(run):
    state = healthy()
    state["aws"].update({
        "s3api list-object-versions drill/": [0, "1000\t5000\r\nNone\r\n200\t30\r\n"],
        "s3api list-object-versions monitor/": [0, "None\r\nNone\r\n"],
    })
    result = run(state, "after")
    assert "drill/ versions, count and bytes: found 1200 5030 (" in result.out
    assert "monitor/ versions, count and bytes: nenalezeno" in result.out


def test_after_masks_two_ids_split_by_one_character(run):
    state = healthy()
    state["aws"]["logs describe-log-groups"] = [0, f"{ACCOUNT}\t{ACCOUNT}\n"]
    result = run(state, "after")
    assert ACCOUNT not in result.out + result.err


@pytest.mark.parametrize("reply", [[255, f"expired {ACCOUNT}\n"], [0, "None\n"]])
def test_no_identity_stops_before_any_other_read(run, reply):
    state = healthy()
    state["aws"]["sts get-caller-identity"] = reply
    result = run(state, "after")
    assert result.code == 1 and "no AWS identity" in result.err
    assert len(result.calls) == 1 and ACCOUNT not in result.out + result.err


def test_wrong_mode_calls_nothing(run):
    result = run(healthy(), "destroy")
    assert result.code == 2 and result.calls == []
