from pathlib import Path

import numpy as np
import pytest
import yaml
from scipy import stats

from labsim import core, triage, triage_rules
from labsim.leak import leak_findings

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "labsim" / "v1"
SETS = ("triage-v1", "triage-llm-v1")


@pytest.fixture(scope="module")
def frozen():
    return {name: (core.read_ndjson(FIXTURES / name / "tasks.ndjson"),
                   core.read_ndjson(FIXTURES / name / "labels.ndjson")) for name in SETS}


@pytest.mark.parametrize("name", SETS)
def test_public_files_rebuild_to_the_same_bytes(name):
    assert triage.check(FIXTURES / name) == []


def test_another_seed_gives_other_bytes():
    split = (("test", 5, 1),)
    same = triage.generate(1, "triage-v1", split), triage.generate(1, "triage-v1", split)
    assert same[0] == same[1]
    assert triage.generate(2, "triage-v1", split) != same[0]


def test_a_changed_label_is_found(tmp_path, monkeypatch):
    monkeypatch.setitem(triage.SETS, "triage-llm-v1", (("test", 20, 1),))
    folder = tmp_path / "s"
    triage.build(folder, "triage-llm-v1", "0" * 40, "2026-12-24T00:00:00Z")
    assert triage.check(folder) == []
    rows = core.read_ndjson(folder / "labels.ndjson")
    rows[0]["ambiguous"] = not rows[0]["ambiguous"]
    core.write_ndjson(folder / "labels.ndjson", rows)
    triage.stamp(folder)
    assert core.validate_taskset(folder) == []
    assert triage.check(folder) == ["labels.ndjson: differs from the rebuilt file"]


def test_build_refuses_a_folder_with_files(tmp_path):
    (tmp_path / "x").write_text("x")
    with pytest.raises(ValueError):
        triage.build(tmp_path, "triage-llm-v1", "0" * 40, "2026-12-24T00:00:00Z")


def test_splits_and_groups(frozen):
    tasks = [t for t in frozen["triage-v1"][0]]
    by_split = {}
    for t in tasks:
        by_split.setdefault(t["split"], {}).setdefault(t["group_id"], []).append(t["variant_no"])
    assert {s: len(g) for s, g in by_split.items() if s != "holdout"} == {
        "train": 750, "calibration": 1000, "test": 1000}
    assert all(v == [1, 2, 3, 4] for v in by_split["train"].values())
    assert all(v == [1] for s in ("calibration", "test") for v in by_split[s].values())
    groups = [set(g) for g in by_split.values()]
    assert sum(map(len, groups)) == len(set().union(*groups))


def test_the_two_sets_share_no_id(frozen):
    for field in ("task_id", "group_id"):
        a, b = ({t[field] for t in frozen[name][0]} for name in SETS)
        assert not a & b


def test_shares_of_the_truth(frozen):
    """Every published share lies in a 99.9% interval around the count in the set."""
    _, labels = frozen["triage-v1"]
    one_per_group = labels[:3000:4] + labels[3000:]
    n = len(one_per_group)

    def plausible(k, trials, p):
        return stats.binomtest(k, trials, p).pvalue > 0.001

    for name, prior in zip(triage.CLASSES, triage.DGP["priors"]):
        assert plausible(sum(row["fault_class"] == name for row in one_per_group), n, prior)
    assert plausible(sum(row["ambiguous"] for row in one_per_group), n, 0.05)
    assert plausible(sum(row["fault_class"] != row["label_observed"] for row in labels), len(labels), 0.05)
    assert all(row["confuser_class"] != row["fault_class"] for row in labels)
    difficulty = [row["difficulty"] for row in one_per_group]
    assert stats.kstest(difficulty, stats.beta(2, 2).cdf).pvalue > 0.001


# bayes_p

def test_posterior_equals_a_direct_integration():
    rng = np.random.default_rng(5)
    x = rng.normal(0.5, 1.5, (4, 10))
    d = triage.DGP
    sd = (d["signal_noise"]["sd_group"] ** 2 + d["signal_noise"]["sd_variant"] ** 2) ** 0.5
    grid = np.linspace(0, 1, 20001)
    prototypes = np.array([d["prototypes"][c] for c in triage.CLASSES])
    for row, found in zip(x, triage.observed_posterior(x)):
        joint = np.zeros(6)
        for c, name in enumerate(triage.CLASSES):
            for k, q in enumerate(d["confuser_probabilities"][name]):
                mean = lambda w: (1 - w) * prototypes[c] + w * prototypes[k]
                w = 0.5 * grid[:, None]
                clear = stats.norm.pdf(row, mean(w), sd).prod(axis=1) * stats.beta.pdf(grid, 2, 2)
                middle = stats.norm.pdf(row, mean(0.5), sd).prod()
                joint[c] += d["priors"][c] * q * (0.95 * np.trapezoid(clear, grid) + 0.05 * middle)
        p = joint / joint.sum()
        assert found == pytest.approx(0.95 * p + 0.05 * (1 - p) / 5, abs=1e-4)


def test_bayes_p_is_calibrated_and_not_beaten_by_the_rules(frozen):
    tasks, labels = frozen["triage-v1"]
    tasks, labels = tasks[3000:], labels[3000:]
    p = np.array([row["bayes_p"] for row in labels])
    best = triage.observed_posterior([[t[k] for k in core.SIGNALS] for t in tasks]).argmax(axis=1)
    correct = np.array([triage.CLASSES[b] == row["label_observed"] for b, row in zip(best, labels)])
    for part in (p < np.median(p), p >= np.median(p)):
        spread = np.sqrt((p[part] * (1 - p[part])).sum())
        assert abs(correct[part].sum() - p[part].sum()) < 3.5 * spread
    rules = sum(triage_rules.predict(t) == row["label_observed"] for t, row in zip(tasks, labels))
    assert rules < p.sum()


# Rules

@pytest.mark.parametrize("name", SETS)
def test_dgp_states_the_failures_of_the_rules(frozen, name):
    document = yaml.safe_load((FIXTURES / name / "dgp.yaml").read_text(encoding="utf-8"))
    tasks, labels = frozen[name]
    assert document["rules_check"]["splits"] == triage.rule_failures(tasks, labels)
    assert document["classes"] == list(triage.CLASSES)
    assert {key: document[key] for key in triage.DGP} == triage.DGP


def test_rules_read_only_the_signals():
    signals = {k: 0.0 for k in core.SIGNALS}
    for field, name in triage_rules.MAIN_SIGNAL:
        assert triage_rules.predict({**signals, field: 1.5}) == name
    prototypes = triage.DGP["prototypes"]
    for name, values in prototypes.items():
        assert triage_rules.predict(dict(zip(core.SIGNALS, values))) == name


# Leaks

@pytest.mark.parametrize("name", SETS)
def test_no_leak_in_the_frozen_sets(frozen, name):
    files = [p.name for p in (FIXTURES / name).iterdir()] + [name]
    assert leak_findings(*frozen[name], file_names=files) == []


@pytest.mark.parametrize("name", SETS)
def test_lines_have_sorted_keys_and_a_summary_made_from_the_signals(frozen, name):
    for line in (FIXTURES / name / "tasks.ndjson").read_text(encoding="utf-8").splitlines()[:50]:
        keys = [part.split('"')[1] for part in line.replace(", ", " ").split(",")]
        assert keys[0].endswith("f_01") and keys == sorted(keys)
    for t in frozen[name][0]:
        minutes = int(t["summary"].split(" for ")[1].split()[0])
        assert t["summary"] == triage.signal_summary(t["service"], [t[k] for k in core.SIGNALS], minutes)


def _in_id(tasks, truth):
    for t in tasks:
        t["task_id"] = t["task_id"][:-1] + str(triage.CLASSES.index(truth[t["task_id"]]))


def _in_summary(tasks, truth):
    tasks[7]["summary"] = "api: Memory-leak for 5 minutes"


def _in_order(tasks, truth):
    tasks.sort(key=lambda t: truth[t["task_id"]])


def _in_keys(tasks, truth):
    for i, t in enumerate(tasks):
        if truth[t["task_id"]] == "queue_lag":
            tasks[i] = dict(sorted(t.items(), reverse=True))


def _in_fingerprint(tasks, truth):
    for t in tasks:
        t["f_03"] += 0.5 * (truth[t["task_id"]] == "crash_loop")


def _in_service(tasks, truth):
    for t in tasks:
        if truth[t["task_id"]] == "error_burst":
            t["service"] = "api"


@pytest.mark.parametrize("plant, finding", [
    (_in_id, "task_id, last character"), (_in_summary, "summary names a class"),
    (_in_order, "row order, position"), (_in_keys, "key order"), (_in_fingerprint, "f_03"),
    (_in_service, "service"),
])
def test_a_planted_leak_is_found(frozen, plant, finding):
    tasks, labels = frozen["triage-v1"]
    tasks, labels = [dict(t) for t in tasks[3000:]], [dict(row) for row in labels[3000:]]
    truth = {row["task_id"]: row["fault_class"] for row in labels}
    assert leak_findings(tasks, labels) == []
    before = [t["task_id"] for t in tasks]
    plant(tasks, truth)
    if plant is _in_id:
        for row, t in zip(labels, tasks):
            row["task_id"] = t["task_id"]
    else:
        assert sorted(before) == sorted(t["task_id"] for t in tasks)
    assert finding in leak_findings(tasks, labels)


def test_a_file_name_with_a_class_is_found(frozen):
    assert leak_findings(*frozen["triage-llm-v1"], file_names=["tasks-cpu_saturation.ndjson"])
