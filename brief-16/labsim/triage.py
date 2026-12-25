"""Family `triage`: data-generating process, public sets and the owner's holdout.

    python -m labsim.triage build <out_dir> --generator-commit <40 hex> --frozen-at <UTC time>
    python -m labsim.triage check <taskset_dir> [<taskset_dir> ...]
    python -m labsim.triage stamp <taskset_dir> --generator-commit <40 hex> [--frozen-at <UTC time>]
    python -m labsim.triage holdout <triage-v1_dir> --labels-dir <dir outside Git> [--seed-file <file>]
    python -m labsim.triage noise-table
"""

import argparse
import copy
import getpass
import hashlib
import json
import os
import re
import sys
import tempfile
import warnings
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import yaml

from labsim import core, triage_rules

FAMILY = "triage"
PUBLIC_SEED = 20270101
CLASSES = ("cpu_saturation", "memory_leak", "crash_loop", "error_burst", "latency_regression", "queue_lag")

# Order of the prototype columns: x_01 CPU use, x_02 memory use, x_03 restarts, x_04 error rate,
# x_05 latency p95, x_06 queue lag, x_07 memory growth, x_08 CPU throttling, x_09 error log volume,
# x_10 throughput.
DGP = {
    "family": FAMILY,
    "classes": list(CLASSES),
    "priors": [0.30, 0.22, 0.18, 0.14, 0.10, 0.06],
    "services": ["api", "auth", "billing", "catalog", "checkout", "gateway", "search", "worker"],
    "prototypes": {
        "cpu_saturation": [3.0, 0.4, 0.0, 0.3, 1.6, 0.8, 0.0, 2.6, 0.2, -0.6],
        "memory_leak": [0.4, 2.8, 1.0, 0.3, 0.8, 0.2, 2.8, 0.0, 0.4, -0.3],
        "crash_loop": [0.0, 0.6, 3.2, 1.6, 0.4, 0.6, 0.4, 0.0, 1.8, -1.4],
        "error_burst": [0.3, 0.1, 0.4, 3.0, 0.8, 0.2, 0.0, 0.0, 2.6, -0.6],
        "latency_regression": [0.6, 0.3, 0.0, 0.5, 3.0, 1.2, 0.0, 0.4, 0.3, -0.9],
        "queue_lag": [0.3, 0.3, 0.1, 0.3, 1.2, 3.2, 0.0, 0.1, 0.2, -1.6],
    },
    # Row: true class. Column: confuser, in the order of `classes`.
    "confuser_probabilities": {
        "cpu_saturation": [0.0, 0.10, 0.05, 0.05, 0.50, 0.30],
        "memory_leak": [0.25, 0.0, 0.50, 0.05, 0.15, 0.05],
        "crash_loop": [0.05, 0.35, 0.0, 0.50, 0.05, 0.05],
        "error_burst": [0.05, 0.05, 0.50, 0.0, 0.35, 0.05],
        "latency_regression": [0.35, 0.05, 0.05, 0.20, 0.0, 0.35],
        "queue_lag": [0.25, 0.05, 0.05, 0.10, 0.55, 0.0],
    },
    "difficulty": {"distribution": "beta", "a": 2, "b": 2, "max_confuser_weight": 0.5},
    "ambiguous": {"probability": 0.05, "confuser_weight": 0.5},
    "label_noise": {"probability": 0.05, "replacement": "uniform over the five other classes, per task"},
    "signal_noise": {"sd_group": 1.0, "sd_variant": 0.25},
    "fingerprint": {"sd_group": 1.0, "sd_variant": 0.05},
    "time": {"start": "2027-01-04T00:00:00Z", "window_minutes": 40320, "variant_step_minutes": [5, 45],
             "duration_minutes": [3, 60]},
    "summary": {"threshold": 1.0, "signals_named": 2},
    "bayes_p": {
        "definition": "largest posterior probability of label_observed given x_01 to x_10 of the line",
        "difficulty_grid": 200,
    },
}

# Split, number of groups, variants per group. The holdout follows after the public splits.
SETS = {
    "triage-v1": (("train", 750, 4), ("calibration", 1000, 1), ("test", 1000, 1), ("holdout", 1000, 1)),
    "triage-llm-v1": (("development", 60, 1), ("calibration", 200, 1), ("test", 200, 1)),
}

# The words differ from the class names on purpose: "queue lag" would name a class.
SIGNAL_WORDS = ("CPU use", "memory use", "restarts", "error rate", "p95 response time", "backlog age",
                "memory growth", "CPU throttling", "error log volume", "throughput")


# Data-generating process

def signal_summary(service, x, minutes):
    """Text made from the signals of the line, never from the label."""
    named = [i for i in sorted(range(10), key=lambda i: (-abs(x[i]), i))
             if abs(x[i]) >= DGP["summary"]["threshold"]][:DGP["summary"]["signals_named"]]
    above = [SIGNAL_WORDS[i] for i in named if x[i] > 0]
    below = [SIGNAL_WORDS[i] for i in named if x[i] < 0]
    parts = [f"{' and '.join(words)} {side} baseline"
             for words, side in ((above, "above"), (below, "below")) if words]
    return f"{service}: {', '.join(parts) or 'signals close to baseline'} for {minutes} minutes"


def _rounded(values):
    return [float(core.dumps_line({"v": float(v)})[5:-1]) for v in values]


def generate(root_seed, taskset_id, splits, first_group=0, first_task=0, dgp=DGP):
    """Return (tasks, labels) for splits = ((name, groups, variants), ...)."""
    def rng(purpose, index):
        return core.rng_for(root_seed, FAMILY, taskset_id, purpose, index)

    classes = dgp["classes"]
    prototypes = np.array([dgp["prototypes"][c] for c in classes])
    confusers = np.array([dgp["confuser_probabilities"][c] for c in classes])
    start = datetime.strptime(dgp["time"]["start"], "%Y-%m-%dT%H:%M:%SZ")
    noise, prints = dgp["signal_noise"], dgp["fingerprint"]
    tasks, labels = [], []
    g, index = first_group, first_task

    for split, groups, variants in splits:
        for _ in range(groups):
            truth = rng("truth", g)
            true = int(truth.choice(6, p=dgp["priors"]))
            confuser = int(truth.choice(6, p=confusers[true]))
            difficulty = _rounded([truth.beta(dgp["difficulty"]["a"], dgp["difficulty"]["b"])])[0]
            ambiguous = bool(truth.random() < dgp["ambiguous"]["probability"])
            weight = (dgp["ambiguous"]["confuser_weight"] if ambiguous
                      else dgp["difficulty"]["max_confuser_weight"] * difficulty)
            mean = (1 - weight) * prototypes[true] + weight * prototypes[confuser]
            mean = mean + noise["sd_group"] * rng("group_signal", g).standard_normal(10)
            fingerprint = prints["sd_group"] * rng("group", g).standard_normal(6)
            context = rng("group_context", g)
            service = dgp["services"][int(context.integers(len(dgp["services"])))]
            when = start + timedelta(minutes=int(context.integers(dgp["time"]["window_minutes"])))

            for variant in range(1, variants + 1):
                x = _rounded(mean + noise["sd_variant"] * rng("signal", index).standard_normal(10))
                f = _rounded(fingerprint + prints["sd_variant"] * rng("fingerprint", index).standard_normal(6))
                context = rng("context", index)
                low, high = dgp["time"]["duration_minutes"]
                minutes = int(context.integers(low, high + 1))
                if variant > 1:
                    low, high = dgp["time"]["variant_step_minutes"]
                    when += timedelta(minutes=int(context.integers(low, high + 1)))
                label = rng("label", index)
                observed = true
                if label.random() < dgp["label_noise"]["probability"]:
                    observed = [c for c in range(6) if c != true][int(label.integers(5))]

                task_id = core.task_id(taskset_id, index)
                tasks.append({
                    "task_id": task_id, "group_id": core.group_id(taskset_id, g), "variant_no": variant,
                    "split": split, "service": service, "ts": when.strftime("%Y-%m-%dT%H:%M:%SZ"),
                    "summary": signal_summary(service, x, minutes),
                    **dict(zip(core.SIGNALS, x)), **dict(zip(core.FINGERPRINT, f)),
                })
                labels.append({
                    "task_id": task_id, "fault_class": classes[true], "difficulty": difficulty,
                    "confuser_class": classes[confuser], "ambiguous": ambiguous,
                    "label_observed": classes[observed],
                })
                index += 1
            g += 1

    if tasks:
        best = observed_posterior([[t[k] for k in core.SIGNALS] for t in tasks], dgp).max(axis=1)
        for row, p in zip(labels, best):
            row["bayes_p"] = float(p)
    return tasks, labels


def observed_posterior(x, dgp=DGP):
    """P(label_observed = c | x) for each row of x, under the DGP.

    For a true class c and a confuser k the signals are normal around a point on the line from the
    prototype of c to that of k. The unknown difficulty is integrated over its Beta(2,2) density with a
    midpoint grid; ambiguous tasks sit at one fixed point. Summing over k with its probability and
    multiplying by the prior gives the posterior of the true class, and label noise mixes it.
    The service, time, text and fingerprint do not depend on the class, so they add nothing.
    """
    x = np.asarray(x, dtype=float)
    classes = dgp["classes"]
    prototypes = np.array([dgp["prototypes"][c] for c in classes])
    variance = dgp["signal_noise"]["sd_group"] ** 2 + dgp["signal_noise"]["sd_variant"] ** 2
    if (dgp["difficulty"]["a"], dgp["difficulty"]["b"]) != (2, 2):
        raise ValueError("the grid is written for Beta(2,2)")
    n = dgp["bayes_p"]["difficulty_grid"]
    d = (np.arange(n) + 0.5) / n
    density = 6 * d * (1 - d)
    share_ambiguous = dgp["ambiguous"]["probability"]
    weights = np.append(d * dgp["difficulty"]["max_confuser_weight"], dgp["ambiguous"]["confuser_weight"])
    masses = np.append((1 - share_ambiguous) * density / density.sum(), share_ambiguous)

    joint = np.zeros((len(x), 6))
    # The part of |x|^2 that all classes share is left out, so that exp() stays in range.
    nearest = ((x[:, None, :] - prototypes[None]) ** 2).sum(axis=2).min(axis=1)
    for c, name in enumerate(classes):
        offset = x - prototypes[c]
        for k, q in enumerate(dgp["confuser_probabilities"][name]):
            if q == 0:
                continue
            step = prototypes[k] - prototypes[c]
            square = ((offset ** 2).sum(axis=1)[:, None]
                      - 2 * weights[None] * (offset * step).sum(axis=1)[:, None]
                      + weights[None] ** 2 * (step ** 2).sum())
            likelihood = np.exp(-(square - nearest[:, None]) / (2 * variance))
            joint[:, c] += dgp["priors"][c] * q * (likelihood * masses[None]).sum(axis=1)
    true = joint / joint.sum(axis=1, keepdims=True)
    e = dgp["label_noise"]["probability"]
    return (1 - e) * true + e * (1 - true) / 5


# Public sets

def rule_failures(tasks, labels):
    """Per split: tasks on which the fixed rules differ from label_observed."""
    result = {}
    for task, label in zip(tasks, labels):
        entry = result.setdefault(task["split"], {"failed": 0, "of": 0})
        entry["of"] += 1
        entry["failed"] += triage_rules.predict(task) != label["label_observed"]
    return result


def dgp_document(taskset_id, tasks, labels):
    document = copy.deepcopy(DGP)
    document["taskset_id"] = taskset_id
    document["public_seed"] = PUBLIC_SEED
    document["splits"] = {
        name: {"groups": groups, "variants": variants, "seed": "second" if name == "holdout" else "public"}
        for name, groups, variants in SETS[taskset_id]
    }
    document["rules_check"] = {
        "rule_set": triage_rules.NAME, "graded_on": "label_observed", "splits": rule_failures(tasks, labels),
    }
    return ("# Truth of the data-generating process. No system under test may read this file.\n"
            + yaml.safe_dump(document, sort_keys=False, default_flow_style=None, width=110))


def build(folder, taskset_id, generator_commit, frozen_at):
    """Write the public part of a set into a folder that does not exist yet or is empty."""
    folder = Path(folder)
    if folder.exists() and any(folder.iterdir()):
        raise ValueError(f"{folder.name}: the folder is not empty")
    folder.mkdir(parents=True, exist_ok=True)
    public = [s for s in SETS[taskset_id] if s[0] != "holdout"]
    tasks, labels = generate(PUBLIC_SEED, taskset_id, public)
    core.write_ndjson(folder / "tasks.ndjson", tasks)
    core.write_ndjson(folder / "labels.ndjson", labels)
    (folder / "dgp.yaml").write_bytes(dgp_document(taskset_id, tasks, labels).encode())
    return core.write_manifest(
        folder, taskset_id=taskset_id, family=FAMILY, seed=PUBLIC_SEED,
        splits={name: groups * variants for name, groups, variants in public},
        generator_commit=generator_commit, frozen_at=frozen_at)


def read_manifest(folder):
    return json.loads((Path(folder) / core.MANIFEST).read_text(encoding="utf-8"))


def check(folder):
    """Validate a set and rebuild its public files; return the differences."""
    folder = Path(folder)
    errors = core.validate_taskset(folder)
    if errors:
        return errors
    manifest = read_manifest(folder)
    if manifest["taskset_id"] not in SETS or manifest["seed"] != PUBLIC_SEED:
        return [f"{core.MANIFEST}: not a set of this generator"]
    with tempfile.TemporaryDirectory() as temp:
        rebuilt = build(Path(temp) / "set", manifest["taskset_id"], manifest["generator_commit"],
                        manifest["frozen_at"])
    expected = {f["path"]: f["sha256"] for f in rebuilt["files"]}
    found = {f["path"]: f["sha256"] for f in manifest["files"] if f["path"] != "tasks.holdout.ndjson"}
    errors = [f"{name}: differs from the rebuilt file"
              for name in sorted(expected.keys() | found.keys()) if expected.get(name) != found.get(name)]
    if {k: v for k, v in manifest["splits"].items() if k != "holdout"} != rebuilt["splits"]:
        errors.append(f"{core.MANIFEST}: the public splits differ from the generator")
    return errors


def stamp(folder, generator_commit=None, frozen_at=None, holdout_labels_sha256=None, extra_splits=None):
    """Write the manifest again, with the values of the old one where nothing new is given."""
    old = read_manifest(folder)
    return core.write_manifest(
        folder, taskset_id=old["taskset_id"], family=old["family"], seed=old["seed"],
        splits={**old["splits"], **(extra_splits or {})},
        generator_commit=generator_commit or old["generator_commit"],
        frozen_at=frozen_at or old["frozen_at"],
        holdout_labels_sha256=holdout_labels_sha256 or old.get("holdout_labels_sha256"))


# Holdout: only the owner runs this with the real seed. No message may repeat what was typed.

class Refused(Exception):
    """A safe message for the owner; it never holds the seed or a value from the command line."""


def in_git_work_tree(path):
    path = Path(path).resolve()
    return any((parent / ".git").exists() for parent in (path, *path.parents))


def parse_seed(text):
    text = text.strip()
    if not re.fullmatch(r"[0-9a-fA-F]{32,}", text):
        raise Refused("the second seed must have at least 32 hexadecimal digits and nothing else")
    if len(set(text.lower())) < 8:
        raise Refused("the second seed does not look random")
    return int(text, 16)


def read_seed(seed_file=None):
    if seed_file is not None:
        if in_git_work_tree(Path(seed_file).parent):
            raise Refused("the seed file lies inside a Git work tree")
        try:
            text = Path(seed_file).read_text(encoding="ascii")
        except (OSError, ValueError):
            raise Refused("the seed file cannot be read") from None
        return parse_seed(text)
    with warnings.catch_warnings():
        # getpass falls back to a visible prompt with this warning.
        warnings.simplefilter("error", getpass.GetPassWarning)
        try:
            first = getpass.getpass("Second seed (hidden): ")
            second = getpass.getpass("Again: ")
        except (getpass.GetPassWarning, EOFError, OSError):
            raise Refused("no terminal for a hidden prompt; use --seed-file") from None
    if first != second:
        raise Refused("the two entries differ")
    return parse_seed(first)


def build_holdout(folder, labels_dir, root_seed, frozen_at):
    """Write the holdout labels outside Git, then the task lines and the final manifest."""
    folder, labels_dir = Path(folder), Path(labels_dir)
    if in_git_work_tree(labels_dir):
        raise Refused("holdout labels must not be written inside a Git work tree")
    if labels_dir.resolve() == folder.resolve() or folder.resolve() in labels_dir.resolve().parents:
        raise Refused("holdout labels must not be written into the task set")
    if not labels_dir.is_dir():
        raise Refused("the folder for the labels does not exist")
    if root_seed == PUBLIC_SEED:
        raise Refused("the second seed equals the public seed")
    problems = check(folder)
    if problems:
        raise Refused("the task set does not match this generator: " + "; ".join(problems))
    manifest = read_manifest(folder)
    taskset_id = manifest["taskset_id"]
    splits = SETS[taskset_id]
    if splits[-1][0] != "holdout":
        raise Refused("this task set has no holdout split")
    if "holdout" in manifest["splits"]:
        raise Refused("this task set already has a holdout")

    public = splits[:-1]
    tasks, labels = generate(
        root_seed, taskset_id, splits[-1:], first_group=sum(g for _, g, _ in public),
        first_task=sum(g * v for _, g, v in public))
    content = core.ndjson_bytes(labels)
    digest = hashlib.sha256(content).hexdigest()
    try:
        handle = os.open(labels_dir / core.HOLDOUT_LABELS,
                         os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0), 0o600)
    except FileExistsError:
        raise Refused("a file with holdout labels already exists there; it is not overwritten") from None
    with os.fdopen(handle, "wb") as out:
        out.write(content)
    core.write_ndjson(folder / "tasks.holdout.ndjson", tasks)
    manifest = stamp(folder, frozen_at=frozen_at, holdout_labels_sha256=digest,
                     extra_splits={"holdout": len(tasks)})
    return {
        "tasks": len(tasks), "labels": len(labels),
        "tasks_holdout_sha256": core.sha256_file(folder / "tasks.holdout.ndjson"),
        "holdout_labels_sha256": digest, "taskset_sha256": manifest["taskset_sha256"],
    }


# Choice of the noise

def noise_table(groups=4000):
    """Rules and Bayes rule on scratch tasks, for some values of sd_group. No frozen set is used."""
    rows = []
    for sd in (0.8, 1.0, 1.2, 1.4, 1.6):
        dgp = copy.deepcopy(DGP)
        dgp["signal_noise"]["sd_group"] = sd
        tasks, labels = generate(PUBLIC_SEED, "triage-noise-choice", (("scratch", groups, 1),), dgp=dgp)
        best = observed_posterior([[t[k] for k in core.SIGNALS] for t in tasks], dgp).argmax(axis=1)
        rows.append({
            "sd_group": sd, "tasks": groups, "rules_failed": rule_failures(tasks, labels)["scratch"]["failed"],
            "bayes_rule_failed": sum(CLASSES[b] != row["label_observed"] for b, row in zip(best, labels)),
            "mean_bayes_p": sum(row["bayes_p"] for row in labels) / groups,
        })
    return rows


# Command line

class QuietParser(argparse.ArgumentParser):
    """Usage errors do not repeat the arguments: one of them could be a seed typed by mistake."""

    def error(self, message):
        self.exit(2, f"{self.prog}: wrong arguments (not repeated here). See --help.\n")


def _commit(text):
    if not re.fullmatch(r"[0-9a-f]{40}", text):
        raise argparse.ArgumentTypeError("40 hex characters expected")
    return text


def _utc(text):
    datetime.strptime(text, "%Y-%m-%dT%H:%M:%SZ")
    return text


def main(argv=None):
    parser = QuietParser(prog="labsim.triage", allow_abbrev=False)
    commands = parser.add_subparsers(dest="command", required=True)
    p = commands.add_parser("build", allow_abbrev=False, help="write the public sets into a folder")
    p.add_argument("out", type=Path)
    p.add_argument("--generator-commit", type=_commit, required=True)
    p.add_argument("--frozen-at", type=_utc, required=True)
    p = commands.add_parser("check", allow_abbrev=False, help="validate sets and rebuild the public files")
    p.add_argument("folders", type=Path, nargs="+")
    p = commands.add_parser("stamp", allow_abbrev=False, help="write a new commit or time into the manifest")
    p.add_argument("folder", type=Path)
    p.add_argument("--generator-commit", type=_commit, required=True)
    p.add_argument("--frozen-at", type=_utc)
    p = commands.add_parser("holdout", allow_abbrev=False, help="only the owner: add the holdout split")
    p.add_argument("folder", type=Path)
    p.add_argument("--labels-dir", type=Path, required=True)
    p.add_argument("--seed-file", type=Path)
    p.add_argument("--frozen-at", type=_utc)
    commands.add_parser("noise-table", allow_abbrev=False, help="how the noise level was chosen")
    args = parser.parse_args(argv)

    if args.command == "build":
        for taskset_id in SETS:
            manifest = build(args.out / taskset_id, taskset_id, args.generator_commit, args.frozen_at)
            print(taskset_id, manifest["n_tasks"], manifest["taskset_sha256"])
    elif args.command == "check":
        failed = False
        for folder in args.folders:
            errors = check(folder)
            failed = failed or bool(errors)
            print(f"{folder.name}: {'; '.join(errors) or 'the public files rebuild to the same hashes'}")
        return int(failed)
    elif args.command == "stamp":
        print(stamp(args.folder, args.generator_commit, args.frozen_at)["taskset_sha256"])
    elif args.command == "holdout":
        now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        try:
            if in_git_work_tree(args.labels_dir):  # before the owner types a seed
                raise Refused("holdout labels must not be written inside a Git work tree")
            result = build_holdout(args.folder, args.labels_dir, read_seed(args.seed_file),
                                   args.frozen_at or now)
        except Refused as error:
            print(f"refused: {error}", file=sys.stderr)
            return 1
        for name, value in result.items():
            print(name, value)
    else:
        for row in noise_table():
            print(core.dumps_line(row))
    return 0


if __name__ == "__main__":
    sys.exit(main())
