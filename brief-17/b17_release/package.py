"""Function packages of Brief 17: the same input gives the same bytes. Standard library only.

    python b17_release/package.py stage model|rollback <folder>     copy the code of a function
    python b17_release/package.py zip <folder> <file.zip>
    python b17_release/package.py release --base <zip> --model <onnx> --manifest <json> --out <zip>
"""
import argparse
import hashlib
import json
import shutil
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MAX_UNPACKED = 250 * 1024 * 1024
VARIANTS = (None, "slow", "crash")
# What each function holds: an explicit list, so that no label, dgp.yaml or oof file can slip in.
CODE = {
    "model": (
        "b17_serve/__init__.py", "b17_serve/handler.py", "b17_serve/model.py",
        "b17_rules/__init__.py", "b17_rules/classes.py", "b17_rules/rules-v1.json",
        "b17_data/__init__.py", "b17_data/canonical.py",
    ),
    "rollback": (
        "b17_rollback/__init__.py", "b17_rollback/handler.py",
    ),
}


class PackageError(Exception):
    """A package cannot be built as asked."""


def stage(function: str, folder: Path, root: Path = ROOT) -> None:
    for name in CODE[function]:
        source = root / name
        if not source.is_file():
            raise PackageError(f"{name} is missing")
        target = folder / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)


def write_zip(entries: dict, target: Path) -> str:
    """Write name => bytes with a fixed order, time and mode. Returns the SHA-256 of the zip."""
    if not entries:
        raise PackageError("nothing to pack")
    if sum(len(data) for data in entries.values()) > MAX_UNPACKED:
        raise PackageError(f"more than {MAX_UNPACKED} bytes unpacked")
    with zipfile.ZipFile(target, "w") as archive:
        for name in sorted(entries):
            info = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.create_system = 3
            executable = name.endswith(".so") or ".so." in name.rsplit("/", 1)[-1]
            info.external_attr = (0o100755 if executable else 0o100644) << 16
            archive.writestr(info, entries[name], compresslevel=9)
    return hashlib.sha256(target.read_bytes()).hexdigest()


def zip_folder(folder: Path, target: Path) -> str:
    # A wheel's RECORD lists the hashes of its console scripts, whose first line is the path of the
    # building interpreter: two machines would build different bytes.
    return write_zip({path.relative_to(folder).as_posix(): path.read_bytes()
                      for path in folder.rglob("*") if path.is_file() and "__pycache__" not in path.parts
                      and not (path.name == "RECORD" and path.parent.name.endswith(".dist-info"))}, target)


def release(base: Path, model: Path, manifest: Path, out: Path,
            drill_run_id: str = None, variant: str = None) -> str:
    """The first package of the same commit plus the verified model and its manifest.

    A rollback drill adds drill/drill.json: its run id, and for two defect kinds the variant.
    """
    if variant not in VARIANTS or (variant and not drill_run_id):
        raise PackageError("a variant is slow or crash and belongs to a drill run")
    with zipfile.ZipFile(base) as archive:
        entries = {name: archive.read(name) for name in archive.namelist()}
    if any(name.startswith("model/") for name in entries):
        raise PackageError("the base package already holds a model")
    data, meta = model.read_bytes(), manifest.read_bytes()
    if json.loads(meta).get("artefact_sha256") != hashlib.sha256(data).hexdigest():
        raise PackageError("model.onnx does not match the manifest")
    entries.update({"model/model.onnx": data, "model/manifest.json": meta})
    if drill_run_id:
        drill = {"drill_run_id": drill_run_id, "variant": variant}
        entries["drill/drill.json"] = (json.dumps(drill, sort_keys=True) + "\n").encode("utf-8")
    return write_zip(entries, out)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0], allow_abbrev=False)
    commands = parser.add_subparsers(dest="command", required=True)
    staged = commands.add_parser("stage")
    staged.add_argument("function", choices=sorted(CODE))
    staged.add_argument("folder", type=Path)
    packed = commands.add_parser("zip")
    packed.add_argument("folder", type=Path)
    packed.add_argument("target", type=Path)
    released = commands.add_parser("release")
    for name in ("--base", "--model", "--manifest", "--out"):
        released.add_argument(name, type=Path, required=True)
    released.add_argument("--drill-run-id")
    released.add_argument("--variant", choices=VARIANTS[1:])
    args = parser.parse_args(argv)
    try:
        if args.command == "stage":
            stage(args.function, args.folder)
        elif args.command == "zip":
            print(zip_folder(args.folder, args.target))
        else:
            print(release(args.base, args.model, args.manifest, args.out,
                          args.drill_run_id, args.variant))
    except (PackageError, OSError, ValueError, zipfile.BadZipFile) as error:
        print(f"package: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
