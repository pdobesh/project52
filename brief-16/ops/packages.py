"""Function packages of the stacks: build, check, upload. Standard library and the AWS CLI only.

    python brief-16/ops/packages.py zip <folder> <file.zip>        for a build_package.sh: the same bytes every time
    python brief-16/ops/packages.py build-all                      build job: every stack twice, hashes as job output
    python brief-16/ops/packages.py build --stack 17-serve         plan and apply jobs: the same hashes as the build job
    python brief-16/ops/packages.py upload --stack 17-serve        apply job: packages/<stack>/<sha256>.zip

A brief with a function has brief-NN/tools/build_package.sh <out_dir>, which writes one or more zips. Its stack
declares what it takes, at least one of:

    variable "package_keys"    map(string): file name without .zip => object key
    variable "package_sha256"  string: the SHA-256 of the one zip; the stack builds the key packages/<stack>/<sha256>.zip

The key follows from the content, so a plan needs no upload. A stack with packages that declares `variable
"plan_sha256"` also gets the SHA-256 of brief-NN/plan/analysis-plan-v1.yaml (the file is kept in canonical form).

The zips do not travel between the jobs. Each job builds them again and compares with the hashes of the build job
($PACKAGES, JSON: stack => name => SHA-256). $RUNNER_TEMP/packages holds the zips.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MAX_UNPACKED = 250 * 1024 * 1024  # the limit of Lambda for a zip with its layers
NAME = re.compile(r"[a-z0-9][a-z0-9-]{0,62}")  # "19-monitor" is one
STACK = re.compile(r"[0-9]{2}-[a-z]+")
SHA256 = re.compile(r"[0-9a-f]{64}")
# What a build script gets. Everything else stays out: the ID token variables of the job, tokens, AWS_*.
PASSED_ON = ("PATH", "HOME", "LANG", "TMPDIR", "RUNNER_TEMP", "pythonLocation", "LD_LIBRARY_PATH")


class PackageError(Exception):
    """A package is missing, too big, or not the expected one."""


def zip_folder(folder: Path, target: Path) -> str:
    """Zip a folder without anything that changes between two builds: order, times, owners, modes."""
    files = sorted(path for path in folder.rglob("*") if path.is_file() and "__pycache__" not in path.parts)
    if not files:
        raise PackageError(f"nothing to pack in {folder.name}")
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for path in files:
            info = zipfile.ZipInfo(path.relative_to(folder).as_posix(), date_time=(1980, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.create_system = 3
            info.external_attr = (0o100755 if path.suffix == ".so" or ".so." in path.name else 0o100644) << 16
            archive.writestr(info, path.read_bytes())
    return sha256_of(target)


def sha256_of(path: Path) -> str:
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def check_zip(path: Path, limit: int = MAX_UNPACKED) -> str:
    """The SHA-256 of a package that Lambda can unpack."""
    if not NAME.fullmatch(path.stem):
        raise PackageError(f"the package name {path.name} does not match {NAME.pattern}.zip")
    try:
        with zipfile.ZipFile(path) as archive:
            entries = archive.infolist()
    except zipfile.BadZipFile:
        raise PackageError(f"{path.name} is not a zip file") from None
    names = [entry.filename for entry in entries]
    if not names:
        raise PackageError(f"{path.name} is empty")
    if len(set(names)) != len(names):
        raise PackageError(f"{path.name} holds a path twice")
    if any(name.startswith("/") or "\\" in name or ".." in name.split("/") for name in names):
        raise PackageError(f"{path.name} holds a path outside the package")
    unpacked = sum(entry.file_size for entry in entries)
    if unpacked > limit:
        raise PackageError(f"{path.name} has {unpacked} bytes unpacked, the limit is {limit}")
    return sha256_of(path)


def script_of(stack: str, root: Path) -> Path:
    if not STACK.fullmatch(stack):
        raise PackageError("a stack looks like 16-base")
    return root / f"brief-{stack[:2]}" / "tools" / "build_package.sh"


def declares(stack: str, variable: str, root: Path) -> bool:
    folder = root / f"brief-{stack[:2]}/infra/{stack}"
    text = "".join(p.read_text(encoding="utf-8") for p in folder.glob("*.tf"))
    return re.search(rf'^variable\s+"{variable}"', text, re.MULTILINE) is not None


def stack_inputs(stack: str, found: dict[str, str], root: Path) -> dict:
    """The Terraform inputs of a stack with packages: only the variables that it declares."""
    inputs = {}
    if declares(stack, "package_keys", root):
        inputs["package_keys"] = {name: object_key(stack, sha256) for name, sha256 in found.items()}
    if declares(stack, "package_sha256", root):
        (inputs["package_sha256"],) = found.values()  # build() checked that there is one zip
    if declares(stack, "plan_sha256", root):
        plan = root / f"brief-{stack[:2]}" / "plan" / "analysis-plan-v1.yaml"
        if not plan.is_file():
            raise PackageError(f'{stack} declares "plan_sha256", but {plan.relative_to(root).as_posix()} is missing')
        inputs["plan_sha256"] = sha256_of(plan)
    return inputs


def build(stack: str, out: Path, root: Path = ROOT, env=os.environ) -> dict[str, str]:
    """Run the script of the stack's brief. Returns name => SHA-256; empty for a brief without the script."""
    script = script_of(stack, root)
    if not script.is_file():
        return {}
    single = declares(stack, "package_sha256", root)
    if not single and not declares(stack, "package_keys", root):
        raise PackageError(f'{stack} has packages, but no variable "package_keys" or "package_sha256" that takes them')
    out.mkdir(parents=True, exist_ok=True)
    if any(out.iterdir()):
        raise PackageError("the output folder is not empty")
    clean = {name: env[name] for name in PASSED_ON if name in env}
    done = subprocess.run(["bash", script.as_posix(), out.as_posix()], cwd=script.parents[1], env=clean, check=False)
    if done.returncode:
        raise PackageError(f"build_package.sh of {stack} ended with code {done.returncode}")
    zips = sorted(out.glob("*.zip"))
    if not zips:
        raise PackageError(f"build_package.sh of {stack} wrote no zip")
    if single and len(zips) != 1:
        raise PackageError(f'{stack} declares "package_sha256", but build_package.sh wrote {len(zips)} zips')
    return {path.stem: check_zip(path) for path in zips}


def build_twice(stack: str, root: Path = ROOT, env=os.environ) -> dict[str, str]:
    with tempfile.TemporaryDirectory() as folder:
        first = build(stack, Path(folder) / "1", root, env)
        second = build(stack, Path(folder) / "2", root, env)
    if first != second:
        raise PackageError(f"two builds of {stack} differ: {sorted(first.items())} and {sorted(second.items())}")
    return first


def object_key(stack: str, sha256: str) -> str:
    return f"packages/{stack}/{sha256}.zip"


def expected_for(stack: str, env) -> dict[str, str]:
    expected = json.loads(env.get("PACKAGES") or "null")
    if not isinstance(expected, dict) or stack not in expected:
        raise PackageError(f"PACKAGES of the build job does not name {stack}")
    return expected[stack]


def upload(stack: str, folder: Path, expected: dict[str, str], env, run=subprocess.run) -> None:
    account = env.get("MASK_ACCOUNT_ID", "")
    if not re.fullmatch(r"[0-9]{12}", account):
        raise PackageError("MASK_ACCOUNT_ID is missing: run tools/oidc_env.sh first")
    bucket = f"rl-ds-registry-{account}-eu-north-1"

    def s3api(*arguments: str):
        return run(["aws", "s3api", *arguments, "--bucket", bucket], capture_output=True, text=True, check=False)

    for name, sha256 in sorted(expected.items()):
        path = folder / f"{name}.zip"
        if not SHA256.fullmatch(sha256) or check_zip(path) != sha256:
            raise PackageError(f"{path.name} is not the package of the build job")
        key, checksum = object_key(stack, sha256), base64.b64encode(bytes.fromhex(sha256)).decode()
        # S3 compares the checksum with what arrived.
        done = s3api("put-object", "--key", key, "--body", str(path), "--if-none-match", "*",
                     "--checksum-algorithm", "SHA256", "--checksum-sha256", checksum)
        if done.returncode and "PreconditionFailed" in done.stderr:
            found = s3api("head-object", "--key", key, "--checksum-mode", "ENABLED",
                          "--query", "ChecksumSHA256", "--output", "text")
            if found.returncode or found.stdout.strip() != checksum:
                raise PackageError(f"{key} exists, and its content could not be confirmed")
            print(f"{key} is there already")
        elif done.returncode:
            raise PackageError(f"the upload of {key} failed: {' '.join(done.stderr.split()[:60])}")
        else:
            print(f"uploaded {key}")


def main(argv: list[str] | None = None, env=os.environ, root: Path = ROOT) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0], allow_abbrev=False)
    commands = parser.add_subparsers(dest="command", required=True)
    pack = commands.add_parser("zip")
    pack.add_argument("folder", type=Path)
    pack.add_argument("target", type=Path)
    commands.add_parser("build-all")
    for name in ("build", "upload"):
        commands.add_parser(name).add_argument("--stack", required=True)
    args = parser.parse_args(argv)
    try:
        if args.command == "zip":
            print(zip_folder(args.folder, args.target))
        elif args.command == "build-all":
            stacks = sorted(p.name for p in root.glob("brief-*/infra/*") if STACK.fullmatch(p.name) and any(p.glob("*.tf")))
            packages = {stack: build_twice(stack, root, env) for stack in stacks}
            with open(env["GITHUB_OUTPUT"], "a", encoding="utf-8") as file:
                file.write(f"packages={json.dumps(packages, sort_keys=True)}\n")
            print(json.dumps(packages, sort_keys=True, indent=1))
        else:
            expected, folder = expected_for(args.stack, env), Path(env["RUNNER_TEMP"]) / "packages"
            if args.command == "upload":
                upload(args.stack, folder, expected, env)
            else:
                found = build(args.stack, folder, root, env)
                if found != expected:
                    raise PackageError(f"this build of {args.stack} differs from the build job: {found}")
                if found:
                    inputs = stack_inputs(args.stack, found, root)
                    target = Path(env["RUNNER_TEMP"]) / "packages.tfvars.json"
                    target.write_text(json.dumps(inputs, sort_keys=True), encoding="utf-8")
                print(f"{args.stack}: {len(found)} packages, as in the build job")
    except (PackageError, OSError) as error:
        sys.path.insert(0, str(ROOT / "tools"))
        from mask import mask

        print(f"packages: {mask(str(error), env.get('MASK_ACCOUNT_ID') or None)}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
