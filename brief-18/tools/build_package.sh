#!/usr/bin/env bash
# Build the zips of rl-ds-decide and rl-ds-audit. Called by brief-16/ops/packages.py, without credentials.
#
#   bash brief-18/tools/build_package.sh <out_dir>
#
# Both packages hold our own files only: the standard library and the boto3 of the Lambda runtime are enough (ADR 0002).
# The lists below are the whole content. rl-ds-decide must never get a label, a task set or b18_audit. The audit labels
# are made here from the frozen task set and go into rl-ds-audit alone.
set -euo pipefail

out="${1:?give the output folder}"
mkdir -p "$out"
out="$(cd "$out" && pwd)"
brief="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
repo="$(cd "$brief/.." && pwd)"
taskset="$repo/brief-16/fixtures/labsim/v1/triage-v1"

python="${PYTHON:-python}"
command -v "$python" > /dev/null || python=python3
export PYTHONDONTWRITEBYTECODE=1

work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT

copy() { # <package folder> <file>...
  local target="$work/$1"
  shift
  mkdir "$target"
  (cd "$brief" && cp --parents "$@" "$target")
}

copy rl-ds-decide \
  b18_certify/__init__.py b18_certify/score.py \
  b18_decide/__init__.py b18_decide/canon.py b18_decide/core.py b18_decide/handler.py \
  policy/policy-v1.json
copy rl-ds-audit \
  b18_audit/__init__.py b18_audit/cusum.py b18_audit/handler.py b18_audit/streams.py

# The task set must be the frozen one, and the one that the policy names.
"$python" - "$taskset" "$brief/policy/policy-v1.json" << 'CHECK'
import hashlib, json, pathlib, sys

folder, policy = pathlib.Path(sys.argv[1]), json.loads(pathlib.Path(sys.argv[2]).read_text(encoding="utf-8"))
sums = (folder / "SHA256SUMS").read_bytes()
expected = dict(reversed(line.split(maxsplit=1)) for line in sums.decode("utf-8").splitlines())
for name in ("tasks.ndjson", "labels.ndjson"):
    if expected.get(name) != hashlib.sha256((folder / name).read_bytes()).hexdigest():
        sys.exit(f"build_package: {name} differs from SHA256SUMS")
if policy["taskset_sha256"] is None:
    print("build_package: the policy is not final, so rl-ds-decide will escalate everything", file=sys.stderr)
elif policy["taskset_sha256"] != hashlib.sha256(sums).hexdigest():
    sys.exit("build_package: the policy names another task set")
CHECK

# The generator needs numpy; the functions do not.
version="$(sed -n 's/^numpy==\([^ ]*\).*/\1/p' "$brief/tools/requirements-build.txt")"
if ! "$python" -c "import numpy, sys; sys.exit(numpy.__version__ != '$version')" 2> /dev/null; then
  "$python" -m pip install --quiet --disable-pip-version-check --require-hashes --no-deps --only-binary=:all: \
    --target "$work/numpy" -r "$brief/tools/requirements-build.txt"
  export PYTHONPATH="$work/numpy"
fi
(cd "$brief" && "$python" -m b18_audit.streams audit-labels --taskset "$taskset" \
  --out "$work/rl-ds-audit/b18_audit/audit-labels.ndjson" > /dev/null)

for name in rl-ds-decide rl-ds-audit; do
  echo "$name $("$python" "$repo/brief-16/ops/packages.py" zip "$work/$name" "$out/$name.zip")"
done
