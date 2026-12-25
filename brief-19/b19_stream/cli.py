"""Command line of the stream generator. Run from brief-19/ with PYTHONPATH=.

    python -m b19_stream.cli build <out_dir> --generator-commit <40 hex> --frozen-at <UTC> [--jobs N]
    python -m b19_stream.cli build <out_dir> (--split NAME | --stream S) [--taskset ID]
    python -m b19_stream.cli check [<set_dir> ...] [--full] [--jobs N]
    python -m b19_stream.cli stamp <set_dir> --generator-commit <40 hex> [--frozen-at <UTC>]
    python -m b19_stream.cli noise-table
    python -m b19_stream.cli stub [<out_dir>] --generator-commit <40 hex> --frozen-at <UTC>

`build` with --split or --stream writes only those row files, with the bytes of a full build.
"""

import argparse
import json
import platform
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

from b19_stream import core, dgp, generate, layout

PACKAGE = Path(__file__).resolve().parent
BRIEF = PACKAGE.parent
STREAM_V1 = BRIEF / "fixtures" / "labsim" / "v1" / layout.TASKSET_ID
STUB = BRIEF / "fixtures" / "stub"
# Offline subset of the rebuild: the reference and one stream per split and drift type.
SUBSET_STREAMS = (0, 30, 60, 80, 100, 120, 140, 160)


def data_names(taskset_id, s):
    stem = "reference" if s is None else layout.stream_id(taskset_id, s)
    return f"data/{stem}.tasks.ndjson", f"data/{stem}.labels.ndjson"


def write_unit(folder, taskset_id, s):
    """Write the two files of the reference (s=None) or of one stream; return their manifest entries."""
    folder = Path(folder)
    form = layout.shape(taskset_id)
    count = form.reference_batches if s is None else form.stream_batches
    names = data_names(taskset_id, s)
    (folder / "data").mkdir(parents=True, exist_ok=True)
    with open(folder / names[0], "wb") as tasks_file, open(folder / names[1], "wb") as labels_file:
        for b in range(count):
            tasks, labels = generate.generate_batch(taskset_id, s, b)
            tasks_file.write(generate.task_bytes(tasks))
            labels_file.write(generate.label_bytes(labels))
    return [core.file_entry(folder, name) for name in names]


def write_units(folder, taskset_id, units, jobs=1):
    args = [(folder, taskset_id, s) for s in units]
    if jobs <= 1:
        results = [write_unit(*a) for a in args]
    else:
        with ProcessPoolExecutor(max_workers=jobs) as pool:
            results = list(pool.map(write_unit, *zip(*args)))
    return [entry for pair in results for entry in pair]


def write_truth(folder, taskset_id):
    """dgp.yaml and injections.ndjson."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "dgp.yaml").write_bytes(
        dgp.document_bytes(taskset_id, layout.ROOT_SEED, layout.description(taskset_id)))
    (folder / "injections.ndjson").write_bytes(layout.injections_bytes(taskset_id))
    return [core.file_entry(folder, name) for name in ("dgp.yaml", "injections.ndjson")]


def check_generator_commit(commit):
    """stream-v1 is built only from the committed generator."""
    def git(*args):
        return subprocess.run(["git", "-C", str(PACKAGE), *args], capture_output=True, text=True)

    changed = git("diff", "--quiet", commit, "--", ".").returncode
    untracked = git("ls-files", "--others", "--exclude-standard", "--", ".")
    if changed != 0 or untracked.returncode != 0 or untracked.stdout.strip():
        raise ValueError("b19_stream/ differs from generator_commit; commit the generator first")


def build(folder, taskset_id, generator_commit, frozen_at, jobs=1):
    """Write a whole set into a folder that does not exist yet or is empty."""
    folder = Path(folder)
    if not core.HEX40.fullmatch(generator_commit) or not frozen_at.endswith("Z"):
        raise ValueError("generator_commit needs 40 hex characters and frozen_at must end with Z")
    if folder.exists() and any(folder.iterdir()):
        raise ValueError(f"{folder.name}: the folder is not empty")
    files = write_truth(folder, taskset_id)
    units = [None, *range(layout.shape(taskset_id).n_streams)]
    files += write_units(folder, taskset_id, units, jobs)
    return core.write_manifest(
        folder, taskset_id=taskset_id, family=layout.FAMILY, seed=layout.ROOT_SEED,
        splits=layout.splits(taskset_id), generator_commit=generator_commit, frozen_at=frozen_at,
        files=files)


def partial_units(taskset_id, split, stream):
    if stream is not None:
        layout.split_of(stream, taskset_id)  # range check
        return [stream]
    if split == "reference":
        return [None]
    units = [s for s in range(layout.shape(taskset_id).n_streams) if layout.split_of(s, taskset_id) == split]
    if not units:
        raise ValueError(f"no split {split} in {taskset_id}")
    return units


def first_difference(have, rebuilt):
    """First differing line and field of two NDJSON files."""
    with open(have, "rb") as a, open(rebuilt, "rb") as b:
        number = 0
        while True:
            number += 1
            left, right = a.readline(), b.readline()
            if not left and not right:
                return None
            if left != right:
                break
    try:
        x, y = json.loads(left), json.loads(right)
        fields = sorted(k for k in set(x) | set(y) if x.get(k) != y.get(k))
    except (ValueError, AttributeError):
        fields = []
    return f"line {number}, fields {fields}"


def check(folder, full=False, jobs=1):
    """Validate a set and rebuild it (the offline subset unless `full`); return the differences."""
    folder = Path(folder)
    errors = core.validate_taskset(folder, allow_missing=("data/*",))
    manifest_path = folder / core.MANIFEST
    if not manifest_path.is_file():
        return errors
    manifest = json.loads(manifest_path.read_bytes())
    taskset_id = manifest["taskset_id"]
    form = layout.shape(taskset_id)
    if manifest["splits"] != layout.splits(taskset_id) or manifest["seed"] != layout.ROOT_SEED:
        errors.append(f"{core.MANIFEST}: splits or seed differ from the generator")
    every = [None, *range(form.n_streams)]
    listed = {f["path"]: f for f in manifest["files"]}
    expected = {"dgp.yaml", "injections.ndjson"}.union(*(data_names(taskset_id, s) for s in every))
    if set(listed) != expected:
        errors.append(f"{core.MANIFEST}: the list of files differs from the layout")
    units = every if full or form != layout.FULL_SHAPE else [None, *SUBSET_STREAMS]
    with tempfile.TemporaryDirectory() as tmp:
        for entry in write_truth(tmp, taskset_id) + write_units(tmp, taskset_id, units, jobs):
            name = entry["path"]
            if listed.get(name) == entry:
                continue
            text = f"{name}: the rebuild differs from the manifest"
            if (folder / name).is_file():
                where = first_difference(folder / name, Path(tmp) / name)
                if where:
                    text += f" ({where})"
            errors.append(text)
    return errors


def environment():
    libc = " ".join(platform.libc_ver()) or "unknown"
    try:
        flags = np.show_config(mode="dicts")["SIMD Extensions"]["found"]
    except (TypeError, KeyError):
        flags = "unknown"
    return f"libc {libc}, numpy {np.__version__}, cpu features {flags}"


def stamp(folder, generator_commit, frozen_at=None):
    """Rewrite manifest.json only; taskset_sha256 does not change."""
    folder = Path(folder)
    manifest = json.loads((folder / core.MANIFEST).read_bytes())
    if not core.HEX40.fullmatch(generator_commit) or (frozen_at and not frozen_at.endswith("Z")):
        raise ValueError("generator_commit needs 40 hex characters and frozen_at must end with Z")
    manifest["generator_commit"] = generator_commit
    manifest["frozen_at"] = frozen_at or manifest["frozen_at"]
    (folder / core.MANIFEST).write_bytes(core.manifest_bytes(manifest))
    return manifest


def noise_table(grid=dgp.NOISE_GRID, batches=100):
    """Errors of the step-3 scorer on a held-out set without injections, per noise sd S.

    Trains on `batches` batches of `stream-noise-choice` and counts errors on the next `batches`.
    """
    from b19_score import train_standin  # only this command needs the scorer

    result = []
    for noise_sd in grid:
        sets = []
        for first in (0, batches):
            tasks, labels = [], []
            for big_b in range(first, first + batches):
                more = generate.make_batch("stream-noise-choice", big_b, big_b, "reference",
                                           noise_sd=noise_sd)
                tasks += more[0]
                labels += more[1]
            sets.append((tasks, labels))
        model = train_standin.train(*sets[0])
        tasks, labels = sets[1]
        x = np.array([[t[k] for k in dgp.SIGNALS] for t in tasks])
        z = (x - np.array(model["mean"])) / np.array(model["scale"])
        coef = np.array(model["coef"])
        scores = np.tile(np.array(model["intercept"]), (len(tasks), 1))
        for j in range(10):
            scores = scores + z[:, j:j + 1] * coef[None, :, j]
        pred = [model["classes"][c] for c in scores.argmax(axis=1)]
        errors = sum(p != row["label_observed"] for p, row in zip(pred, labels))
        result.append({"noise_sd": noise_sd, "errors": errors, "of": len(tasks)})
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(prog="b19_stream.cli")
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("build", "stub"):
        p = sub.add_parser(name)
        if name == "build":
            p.add_argument("out_dir")
            p.add_argument("--taskset", default=layout.TASKSET_ID)
            p.add_argument("--split")
            p.add_argument("--stream", type=int)
        else:
            p.add_argument("out_dir", nargs="?", default=str(STUB))
        p.add_argument("--generator-commit")
        p.add_argument("--frozen-at")
        p.add_argument("--jobs", type=int, default=1)
    p = sub.add_parser("check")
    p.add_argument("set_dirs", nargs="*")
    p.add_argument("--full", action="store_true")
    p.add_argument("--jobs", type=int, default=1)
    p = sub.add_parser("stamp")
    p.add_argument("set_dir")
    p.add_argument("--generator-commit", required=True)
    p.add_argument("--frozen-at")
    sub.add_parser("noise-table")
    args = parser.parse_args(argv)
    started = time.monotonic()

    try:
        if args.command in ("build", "stub"):
            taskset_id = layout.STUB_TASKSET_ID if args.command == "stub" else args.taskset
            if args.command == "build" and (args.split or args.stream is not None):
                units = partial_units(taskset_id, args.split, args.stream)
                for entry in write_units(args.out_dir, taskset_id, units, args.jobs):
                    print(f"{entry['sha256']}  {entry['path']}")
            else:
                if not args.generator_commit or not args.frozen_at:
                    raise ValueError("a whole set needs --generator-commit and --frozen-at")
                if taskset_id == layout.TASKSET_ID:
                    check_generator_commit(args.generator_commit)
                manifest = build(args.out_dir, taskset_id, args.generator_commit, args.frozen_at, args.jobs)
                print(f"{taskset_id}: {manifest['n_tasks']} tasks, taskset_sha256 {manifest['taskset_sha256']}")
        elif args.command == "check":
            folders = args.set_dirs or [str(p) for p in (STUB, STREAM_V1) if (p / core.MANIFEST).is_file()]
            if not folders:
                raise ValueError("no task set to check")
            failed = False
            for folder in folders:
                errors = check(folder, args.full, args.jobs)
                for error in errors:
                    print(f"{Path(folder).name}: {error}")
                print(f"{Path(folder).name}: {'FAILED' if errors else 'ok'}")
                failed = failed or bool(errors)
            if failed:
                print(environment())
                return 1
        elif args.command == "stamp":
            print(stamp(args.set_dir, args.generator_commit, args.frozen_at)["taskset_sha256"])
        else:
            for row in noise_table():
                print(f"S={row['noise_sd']:.2f}  errors {row['errors']} of {row['of']}")
    except ValueError as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    print(f"{args.command}: {time.monotonic() - started:.1f} s", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
