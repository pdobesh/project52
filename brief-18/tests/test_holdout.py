"""Custody of the holdout, on made-up tasks and labels that exist only in memory and in tmp_path."""
import hashlib
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

BRIEF = Path(__file__).resolve().parents[1]
if str(BRIEF) not in sys.path:
    sys.path.insert(0, str(BRIEF))

from b18_certify.stats import binom_cdf, cp_bound  # noqa: E402
from b18_decide.canon import sha256_obj  # noqa: E402
from holdout import check_denied_read, leak_scan, reading  # noqa: E402
from holdout import score as sut  # noqa: E402

ARTEFACT, OTHER, PLAN = "a" * 64, "b" * 64, "c" * 64
N = 40
IDS = [hashlib.sha256(f"made-up/{i}".encode()).hexdigest()[:16] for i in range(N)]
JOB = sut.Job("b18-20270201T100000Z-0123abcd", "d" * 40, "111", 1, "2027-02-01T10:00:00Z", "nonce-1")


def sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def ndjson(rows) -> bytes:
    return b"".join(json.dumps(row, sort_keys=True).encode() + b"\n" for row in rows)


def made_up_labels():
    """The model always says queue_lag. Tasks 0 to 2 have another class, task 3 is ambiguous, 39 is wrong too."""
    return [{"task_id": task, "ambiguous": i == 3,
             "label_observed": "memory_leak" if i in (0, 1, 2, 39) else "queue_lag"} for i, task in enumerate(IDS)]


class World:
    """A checkout in tmp_path: 30 tasks pass the cut-off, 10 do not."""

    def __init__(self, folder, certified=True, cutoff=0.8):
        self.paths = sut.Paths(folder / "policy.json", folder / "predictions.ndjson", folder / "taskset")
        self.paths.taskset.mkdir()
        self.labels = ndjson(made_up_labels())
        tasks = ndjson({"task_id": task, "split": "holdout"} for task in IDS)
        sums = f"{sha(tasks)}  tasks.holdout.ndjson\n".encode()
        self.taskset_sha = sha(sums)
        (self.paths.taskset / "tasks.holdout.ndjson").write_bytes(tasks)
        (self.paths.taskset / "SHA256SUMS").write_bytes(sums)
        self.manifest = {"taskset_sha256": self.taskset_sha, "holdout_labels_sha256": sha(self.labels),
                         "files": [{"path": "tasks.holdout.ndjson", "sha256": sha(tasks)}]}
        self.policy = {"schema": "b18-policy/v1", "certified": certified, "cutoff": cutoff, "x": 0.10, "delta": 0.05,
                       "taskset_sha256": self.taskset_sha, "artefact_sha256": ARTEFACT, "plan_sha256": PLAN,
                       "rules_id": "rules-v1"}
        self.rows = [self.row(i, arm) for arm in ("model", "rules") for i in range(N)]
        self.save()

    def row(self, i, arm):
        model = arm == "model"
        return {"taskset_sha256": self.taskset_sha, "task_id": IDS[i], "split": "holdout", "arm": arm, "trial_no": 1,
                "model_id": "triage-clf" if model else "rules-v1", "artefact_sha256": ARTEFACT if model else None,
                "config_hash": None, "pred": "queue_lag" if model else "abstain", "p": None,
                "p_max": (0.9 if i < 30 else 0.5) if model else None, "run_id": "r"}

    def save(self):
        self.paths.policy.write_text(json.dumps(self.policy), encoding="utf-8")
        self.paths.predictions.write_bytes(ndjson(self.rows))
        (self.paths.taskset / "manifest.json").write_text(json.dumps(self.manifest), encoding="utf-8")

    def precheck(self, artefact=ARTEFACT, policy_sha=None):
        return sut.precheck(artefact, policy_sha or sha256_obj(self.policy), self.paths, N)


class Store:
    """Stand-in for AWS that keeps the order of the calls."""

    def __init__(self, labels, table=None):
        self.labels, self.stored_sha, self.version = labels, sha(labels), "v1"
        self.table = {} if table is None else table
        self.alias = {"artefact_sha256": ARTEFACT, "state": "live"}
        self.calls, self.scores, self.fail = [], {}, {}

    def step(self, name):
        self.calls.append(name)
        if name in self.fail:
            raise self.fail[name]

    def live_alias(self, model_id):
        self.step("alias")
        return self.alias

    def label_metadata(self):
        self.step("metadata")
        return self.version, self.stored_sha

    def claim(self, item):
        self.calls.append("claim")
        if item["artefact_sha256"] in self.table:
            raise sut.AlreadyRead
        if "claim" in self.fail:
            raise self.fail["claim"]
        self.table[item["artefact_sha256"]] = dict(item)
        if "after_claim" in self.fail:
            raise self.fail["after_claim"]

    def find_claim(self, artefact):
        self.step("find")
        return self.table.get(artefact)

    def read_labels(self, version):
        assert version == self.version
        self.step("read")
        return self.labels

    def put_score(self, run_id, body):
        self.step("put")
        self.scores[run_id] = body


def go(context, store, job=JOB, publish=None):
    lines, published = [], []
    code = sut.score(context, store, job, publish or published.append, lines.append)
    return SimpleNamespace(code=code, lines=lines, published=published, text="\n".join(lines))


@pytest.fixture
def world(tmp_path):
    return World(tmp_path)


# --- the one read ---------------------------------------------------------------------------------------

def test_score_is_right_and_the_item_is_written_before_the_read(world):
    store = Store(world.labels)
    result = go(world.precheck(), store)
    assert result.code == sut.DONE
    assert store.calls == ["alias", "metadata", "claim", "read", "put"]
    body = json.loads(result.published[0])
    # 30 automated: tasks 0 to 2 wrong and task 3 ambiguous. All 40: 4 differ from label_observed.
    assert (body["policy"]["automated_m"], body["policy"]["errors_k"]) == (30, 4)
    assert (body["model"]["correct"], body["model"]["n"]) == (36, 40)
    assert body["policy"]["lower_bound"] == round(cp_bound(4, 30, 0.95, "lower"), 6)
    assert body["policy"]["contradicted"] is False
    assert store.scores == {JOB.run_id: result.published[0]}
    assert sha(result.published[0]) in result.text


def test_the_item_holds_every_binding(world):
    store = Store(world.labels)
    go(world.precheck(), store)
    item = store.table[ARTEFACT]
    assert set(item) == {
        "artefact_sha256", "claim_nonce", "claimed_at", "git_commit", "github_run_attempt", "github_run_id",
        "holdout_labels_sha256", "label_version_id", "plan_sha256", "policy_sha256", "predictions_sha256", "run_id",
        "taskset_id", "taskset_sha256"}
    assert item["policy_sha256"] == sha256_obj(world.policy) and item["holdout_labels_sha256"] == sha(world.labels)


def test_a_second_start_is_refused_without_a_read(world):
    first = Store(world.labels)
    assert go(world.precheck(), first).code == sut.DONE
    second = Store(world.labels, first.table)
    before = dict(first.table[ARTEFACT])
    result = go(world.precheck(), second, sut.Job("b18-x", "d" * 40, "222", 1, "later", "nonce-2"))
    assert result.code == sut.REFUSED and "already_read" in result.text
    assert "read" not in second.calls and not result.published and not second.scores
    assert second.table[ARTEFACT] == before


def test_another_policy_for_the_same_artefact_is_refused(world):
    table = {ARTEFACT: {"claim_nonce": "older"}}
    world.policy["cutoff"] = 0.4
    world.save()
    store = Store(world.labels, table)
    assert go(world.precheck(), store).code == sut.REFUSED and "read" not in store.calls


def test_an_item_of_another_artefact_does_not_block(world):
    assert go(world.precheck(), Store(world.labels, {OTHER: {}})).code == sut.DONE


@pytest.mark.parametrize("stage", ["read", "publish"])
def test_a_crash_after_the_item_spends_the_read(world, stage):
    store = Store(world.labels)
    broken = None
    if stage == "read":
        store.fail["read"] = OSError("connection lost")
    else:
        def broken(body):
            raise OSError("disk full")
    result = go(world.precheck(), store, publish=broken)
    assert result.code == sut.SPENT and "read_spent=yes" in result.text and not store.scores
    assert ARTEFACT in store.table
    again = Store(world.labels, store.table)
    assert go(world.precheck(), again).code == sut.REFUSED and "read" not in again.calls


def test_a_failed_copy_keeps_the_published_score(world):
    store = Store(world.labels)
    store.fail["put"] = OSError()
    result = go(world.precheck(), store)
    assert result.code == sut.NOT_COPIED and len(result.published) == 1


def test_an_unclear_write_goes_on_only_with_the_own_nonce(world):
    own = Store(world.labels)
    own.fail["after_claim"] = sut.ClaimUnclear()  # written, but the answer was lost
    assert go(world.precheck(), own).code == sut.DONE

    absent = Store(world.labels)
    absent.fail["claim"] = sut.ClaimUnclear()
    result = go(world.precheck(), absent)
    assert result.code == sut.STOPPED and "claim_unclear" in result.text and "read" not in absent.calls

    foreign = Store(world.labels)
    foreign.fail["claim"] = sut.ClaimUnclear()
    foreign.find_claim = lambda artefact: {"claim_nonce": "somebody else"}
    assert go(world.precheck(), foreign).code == sut.REFUSED and "read" not in foreign.calls


# --- stops before the read ---------------------------------------------------------------------------------

def _set(name, value):
    return lambda store: setattr(store, name, value)


@pytest.mark.parametrize("change, code", [
    (_set("alias", {"artefact_sha256": OTHER, "state": "live"}), "alias_points_elsewhere"),
    (_set("alias", {"artefact_sha256": ARTEFACT, "state": "canary"}), "alias_points_elsewhere"),
    (_set("alias", {}), "alias_points_elsewhere"),
    (_set("version", None), "label_object_without_version"),
    (_set("stored_sha", None), "label_object_without_checksum"),
    (_set("stored_sha", "0" * 64), "label_object_hash_differs"),
])
def test_a_stop_before_the_read_leaves_the_counter_empty(world, change, code):
    store = Store(world.labels)
    change(store)
    result = go(world.precheck(), store)
    assert result.code == sut.STOPPED and code in result.text and "read_spent=no" in result.text
    assert store.table == {} and "claim" not in store.calls and "read" not in store.calls


def test_a_defect_in_the_calculation_shows_before_the_read(world, monkeypatch):
    monkeypatch.setattr(sut, "cp_interval", lambda *a: 1 / 0)
    store = Store(world.labels)
    assert go(world.precheck(), store).code == sut.STOPPED and store.table == {}


def test_changed_bytes_give_no_score(world):
    store = Store(world.labels)
    store.labels = world.labels.replace(b"queue_lag", b"crash_loop", 1)  # the metadata still tell the old hash
    result = go(world.precheck(), store)
    assert result.code == sut.SPENT and "labels_hash_differs" in result.text and not result.published


def _edit_rows(edit):
    def change(world):
        edit(world.rows)
    return change


def _edit(name, **values):
    return lambda world: getattr(world, name).update(values)


@pytest.mark.parametrize("change, code", [
    (_edit("policy", artefact_sha256=OTHER), "policy_for_another_artefact"),
    (_edit("policy", schema="other"), "policy_invalid"),
    (_edit("policy", cutoff=None), "policy_invalid"),
    (_edit("policy", taskset_sha256=OTHER), "taskset_hash_differs"),
    (_edit("policy", rules_id="rules-v2"), "predictions_with_other_rules"),
    (lambda world: world.manifest.pop("holdout_labels_sha256"), "manifest_without_holdout"),
    (_edit("manifest", files=[]), "holdout_tasks_hash_differs"),
    (_edit_rows(lambda rows: rows.pop(0)), "predictions_incomplete"),
    (_edit_rows(lambda rows: rows.append(dict(rows[0]))), "predictions_incomplete"),
    (_edit_rows(lambda rows: rows[0].update(trial_no=2)), "predictions_incomplete"),
    (_edit_rows(lambda rows: rows[0].update(artefact_sha256=OTHER)), "predictions_from_another_artefact"),
    (_edit_rows(lambda rows: rows[0].update(model_id="x")), "predictions_from_several_models"),
    (_edit_rows(lambda rows: rows[0].update(taskset_sha256=OTHER)), "predictions_for_another_taskset"),
])
def test_precheck_refuses(world, change, code):
    assert len(world.precheck().automated) == 30  # the same world passes before the change
    change(world)
    world.save()
    with pytest.raises(sut.Stop) as stop:
        world.precheck()
    assert stop.value.code == code


@pytest.mark.parametrize("artefact, policy_sha, code", [
    ("", None, "input_not_a_hash"), ("A" * 64, None, "input_not_a_hash"), (ARTEFACT + "\n", None, "input_not_a_hash"),
    (ARTEFACT, "0" * 64, "policy_hash_differs"), (OTHER, None, "policy_for_another_artefact"),
])
def test_precheck_refuses_wrong_inputs(world, artefact, policy_sha, code):
    with pytest.raises(sut.Stop) as stop:
        world.precheck(artefact, policy_sha)
    assert stop.value.code == code


@pytest.mark.parametrize("cutoff", [None, 0.8])
def test_without_a_certificate_nothing_is_automated(tmp_path, cutoff):
    world = World(tmp_path, certified=False, cutoff=cutoff)
    result = go(world.precheck(), Store(world.labels))
    policy = json.loads(result.published[0])["policy"]
    assert (policy["automated_m"], policy["errors_k"]) == (0, 0)
    assert policy["lower_bound"] is policy["upper_bound"] is policy["contradicted"] is None
    assert json.loads(result.published[0])["model"]["correct"] == 36


# --- nothing tells a label ----------------------------------------------------------------------------------

MARK = "MARKED_CLASS"


def _bad_labels(kind):
    rows = made_up_labels()
    if kind == "unknown_class":
        rows[5]["label_observed"] = MARK
    if kind == "missing_task":
        rows.pop()
    if kind == "repeated_task":
        rows.append(rows[0])
    if kind == "not_boolean":
        rows[5]["ambiguous"] = MARK
    raw = ndjson(rows)
    return raw + f'{{"{MARK}'.encode() if kind == "broken_line" else raw


@pytest.mark.parametrize("kind", ["unknown_class", "missing_task", "repeated_task", "not_boolean", "broken_line"])
def test_malformed_labels_are_named_by_one_code(world, kind):
    raw = _bad_labels(kind)
    world.manifest["holdout_labels_sha256"] = sha(raw)
    world.save()
    result = go(world.precheck(), Store(raw))
    assert result.code == sut.SPENT and "code=labels_malformed" in result.text
    assert MARK not in result.text and not any(task in result.text for task in IDS)


def test_the_text_of_an_unexpected_error_is_not_printed(world, monkeypatch):
    real, calls = sut.task_errors, []

    def failing(rows, labels, trials):
        calls.append(1)
        if len(calls) == 2:  # the first call is the rehearsal
            raise KeyError(MARK)
        return real(rows, labels, trials=trials)

    monkeypatch.setattr(sut, "task_errors", failing)
    result = go(world.precheck(), Store(world.labels))
    assert result.code == sut.SPENT and "code=KeyError" in result.text and MARK not in result.text


def test_output_has_totals_only(world):
    result = go(world.precheck(), Store(world.labels))
    body = json.loads(result.published[0])
    assert set(body) == {
        "artefact_sha256", "git_commit", "holdout_labels_sha256", "model", "n_tasks", "plan_sha256", "policy",
        "policy_sha256", "predictions_sha256", "run_id", "schema", "scored_at", "source", "synthetic", "taskset_id",
        "taskset_sha256"}
    assert set(body["model"]) == {"correct", "error_rule", "interval", "n"}
    assert set(body["policy"]) == {"automated_m", "certified", "contradicted", "delta", "error_rule", "errors_k",
                                   "lower_bound", "upper_bound", "x"}
    text = result.text + result.published[0].decode()
    assert not any(task in text for task in IDS) and not any(name in text for name in sut.CLASSES)


# --- the command ----------------------------------------------------------------------------------------------

def _env(world, tmp_path, **changes):
    return {"ARTEFACT_SHA256": ARTEFACT, "POLICY_SHA256": sha256_obj(world.policy), "GITHUB_REF": "refs/heads/main",
            "GITHUB_SHA": "d" * 40, "GITHUB_RUN_ID": "111", "GITHUB_RUN_ATTEMPT": "1",
            "GITHUB_STEP_SUMMARY": str(tmp_path / "summary.md"), "HOLDOUT_BUCKET": "h", "RUNS_BUCKET": "r", **changes}


def test_the_command_scores_and_writes_the_summary(world, tmp_path, monkeypatch, capsys):
    env, store = _env(world, tmp_path), Store(world.labels)
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", env["GITHUB_STEP_SUMMARY"])
    assert sut.run("score", env, world.paths, N, lambda *buckets: store) == sut.DONE
    (run_id, body), = store.scores.items()
    summary = (tmp_path / "summary.md").read_bytes()
    assert body in summary and sha(body).encode() in summary and body.decode() in capsys.readouterr().out
    assert run_id.startswith("b18-") and store.table[ARTEFACT]["run_id"] == run_id


def test_precheck_and_a_wrong_branch_never_open_aws(world, tmp_path):
    def no_store(*buckets):
        raise AssertionError("AWS was opened")

    assert sut.run("precheck", _env(world, tmp_path), world.paths, N, no_store) == sut.DONE
    assert sut.run("score", _env(world, tmp_path, GITHUB_REF="refs/heads/x"), world.paths, N, no_store) == sut.STOPPED
    assert sut.run("claims", _env(world, tmp_path), world.paths, N, no_store) == sut.STOPPED


# --- the calls to AWS, with a stand-in client --------------------------------------------------------------------

def _aws_store(**clients):
    store = object.__new__(sut.AwsStore)
    store.holdout_bucket, store.runs_bucket = "h", "r"
    for name, client in clients.items():
        setattr(store, name, client)
    return store


@pytest.mark.parametrize("checksum, expected", [
    ("3q2+7w==", "deadbeef"), ("3q2+7w==-2", None), (None, None),
])
def test_only_a_checksum_of_the_whole_object_counts(checksum, expected):
    head = {"VersionId": "v1"} | ({"ChecksumSHA256": checksum} if checksum else {})
    assert _aws_store(s3=SimpleNamespace(head_object=lambda **k: head)).label_metadata() == ("v1", expected)


def test_the_labels_are_asked_for_by_version_and_the_score_is_write_once():
    asked = []

    def get_object(**k):
        asked.append(k)
        return {"Body": SimpleNamespace(read=lambda: b"x")}

    store = _aws_store(s3=SimpleNamespace(get_object=get_object, put_object=lambda **k: asked.append(k)))
    assert store.read_labels("v1") == b"x"
    store.put_score("b18-run", b"{}")
    assert asked[0] == {"Bucket": "h", "Key": "labsim/triage-v1/labels.holdout.ndjson", "VersionId": "v1"}
    assert asked[1]["Key"] == "holdout-scores/b18-run/holdout-score-v1.json" and asked[1]["IfNoneMatch"] == "*"


def test_the_counter_write_is_conditional(monkeypatch):
    class ClientError(Exception):
        def __init__(self, code):
            self.response = {"Error": {"Code": code}}

    exceptions = SimpleNamespace(ClientError=ClientError, BotoCoreError=type("BotoCoreError", (Exception,), {}))
    monkeypatch.setitem(sys.modules, "botocore", SimpleNamespace(exceptions=exceptions))
    monkeypatch.setitem(sys.modules, "botocore.exceptions", exceptions)
    asked = []
    item = {"artefact_sha256": ARTEFACT, "github_run_attempt": 1}
    _aws_store(counter=SimpleNamespace(put_item=lambda **k: asked.append(k))).claim(item)
    assert asked[0]["ConditionExpression"] == "attribute_not_exists(artefact_sha256)"
    assert asked[0]["Item"] == {"artefact_sha256": {"S": ARTEFACT}, "github_run_attempt": {"N": "1"}}

    def refusing(error):
        def put_item(**k):
            raise error
        return _aws_store(counter=SimpleNamespace(put_item=put_item))

    with pytest.raises(sut.AlreadyRead):
        refusing(ClientError("ConditionalCheckFailedException")).claim(item)
    for error in (ClientError("ThrottlingException"), exceptions.BotoCoreError()):
        with pytest.raises(sut.ClaimUnclear):
            refusing(error).claim(item)


def test_the_counter_client_does_not_retry(monkeypatch):
    config = SimpleNamespace(Config=lambda **options: options)
    boto3 = SimpleNamespace(client=lambda service, **options: SimpleNamespace(options=options))
    monkeypatch.setitem(sys.modules, "boto3", boto3)
    monkeypatch.setitem(sys.modules, "botocore", SimpleNamespace(config=config))
    monkeypatch.setitem(sys.modules, "botocore.config", config)
    store = sut.AwsStore("h", "r")
    assert store.counter.options.get("config") == {"retries": {"total_max_attempts": 1}}


# --- step 15: reading the score -----------------------------------------------------------------------------------

THRESHOLDS = {200: 28, 400: 51, 500: 62, 700: 84, 770: 92, 800: 95, 900: 106, 1000: 117}


@pytest.mark.parametrize("m, k", THRESHOLDS.items())
def test_the_certificate_is_contradicted_from_the_threshold_on(m, k):
    assert reading.contradiction_threshold(m) == k
    assert sut.policy_block(True, 0.10, 0.05, m, k)["contradicted"] is True
    assert sut.policy_block(True, 0.10, 0.05, m, k - 1)["contradicted"] is False


def test_bound_and_tail_probability_agree_for_every_count():
    for m in (1, 2, 29, 60):  # the large m are checked at their threshold above
        for k in range(1, m + 1):
            by_tail = 1 - binom_cdf(k - 1, m, 0.10) < 0.05
            assert sut.policy_block(True, 0.10, 0.05, m, k)["contradicted"] is by_tail, (m, k)
    assert reading.contradiction_threshold(1) is None


def _score(m, k, certified=True):
    model = {"correct": 850, "n": 1000, "error_rule": sut.MODEL_RULE,
             "interval": [round(v, 6) for v in sut.cp_interval(850, 1000)]}
    return {"n_tasks": 1000, "model": model, "policy": sut.policy_block(certified, 0.10, 0.05, m, k)}


@pytest.mark.parametrize("m, k, certified, words", [
    (770, 92, True, "is contradicted"), (770, 91, True, "does not support it on its own"),
    (770, 63, True, "the upper bound is at most 0.10"), (0, 0, True, "says nothing"),
    (0, 0, False, "Nothing was certified"),
])
def test_the_sentence_fits_the_counts(m, k, certified, words):
    score = _score(m, k, certified)
    assert reading.problems(score) == [] and words in reading.sentence(score)


@pytest.mark.parametrize("change", [
    lambda s: s["policy"].update(lower_bound=0.2), lambda s: s["policy"].update(contradicted=True),
    lambda s: s["policy"].update(errors_k=61), lambda s: s["policy"].update(errors_k=771),
    lambda s: s["policy"].update(certified=False), lambda s: s["model"].update(correct=851),
    lambda s: s["model"].update(n=999),
])
def test_a_figure_that_does_not_follow_is_found(change):
    score = _score(770, 60)
    assert reading.problems(score) == []
    change(score)
    assert reading.problems(score)


def test_reading_checks_the_hash_of_the_file(tmp_path, capsys):
    path = tmp_path / "score.json"
    path.write_bytes(sut.to_bytes(_score(770, 60)))
    good = sha(path.read_bytes())
    assert reading.main([str(path), "--sha256", good]) == 0
    assert "850 of 1000 correct" in capsys.readouterr().out
    path.write_bytes(path.read_bytes() + b" ")
    assert reading.main([str(path), "--sha256", good]) == 1


# --- denied reads and the scan of the output ------------------------------------------------------------------------

class Refusal(Exception):
    def __init__(self, code, message=""):
        self.response = {"Error": {"Code": code, "Message": message}}


BY_POLICY = Refusal("AccessDenied", "User: arn:aws:sts::<ACCT>:assumed-role/rl-ds-operator/x is not authorized to "
                                    "perform: s3:GetObject with an explicit deny in a resource-based policy")


BY_IDENTITY = Refusal("AccessDenied", "is not authorized to perform: s3:GetObject with an explicit deny in an "
                                      "identity-based policy")


@pytest.mark.parametrize("error, word, code", [
    (BY_POLICY, "denied_by_bucket_policy", 0), (BY_IDENTITY, "denied_by_identity_policy", 2),
    (Refusal("AccessDenied", "Access Denied"), "denied_reason_not_named", 2),
    (Refusal("NoSuchKey"), "unclear", 2), (OSError(), "unclear", 2), (None, "read_went_through", 1),
])
def test_a_denied_read_needs_the_reason(error, word, code):
    asked = []

    def get_object(**k):
        asked.append(k)
        if error:
            raise error

    result = check_denied_read.check(SimpleNamespace(get_object=get_object), "h", "v1")
    assert result == {"current_version": word, "named_version": word}
    assert check_denied_read.exit_code(result) == code
    assert all(call["Range"] == "bytes=0-0" for call in asked) and asked[1]["VersionId"] == "v1"


def test_the_role_comes_from_the_session():
    assert check_denied_read.assumed_role("arn:aws:sts::<ACCT>:assumed-role/rl-ds-operator/x") == "rl-ds-operator"
    assert check_denied_read.assumed_role("arn:aws:iam::<ACCT>:user/claude-ro") is None


def test_the_scan_finds_a_holdout_task_in_a_log(world, tmp_path, capsys):
    logs = tmp_path / "logs"
    logs.mkdir()
    (logs / "job.log").write_bytes(go(world.precheck(), Store(world.labels)).published[0])
    assert leak_scan.main([str(logs)], world.paths) == 0
    (logs / "bad.log").write_text(f"2027-02-01T10:00:00Z {IDS[7]}\n", encoding="utf-8")
    assert leak_scan.main([str(logs)], world.paths) == 1
    assert IDS[7] not in capsys.readouterr().out
    (logs / "bad.log").write_bytes(world.labels)
    assert leak_scan.main([str(logs / "bad.log")], world.paths) == 1
    assert "the label file itself" in capsys.readouterr().out


def test_a_scan_that_cannot_run_is_not_a_pass(world, tmp_path):
    assert leak_scan.main([], world.paths) == 2
    assert leak_scan.main([str(tmp_path / "missing")], world.paths) == 2
    (world.paths.taskset / "tasks.holdout.ndjson").unlink()
    assert leak_scan.main([str(tmp_path)], world.paths) == 2
