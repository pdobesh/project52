#!/usr/bin/env bash
# Function packages of Brief 17: rl-ds-model.zip (code and rules, no model) and rl-ds-model-rollback.zip.
# Usage: tools/build_package.sh <out_dir>. No AWS. pip fetches the hashed wheels of requirements-serve.txt.
set -euo pipefail

[ "$#" -eq 1 ] || { echo "usage: build_package.sh <out_dir>" >&2; exit 2; }
mkdir -p "$1"
out="$(cd "$1" && pwd)"
cd "$(dirname "${BASH_SOURCE[0]}")/.."

export PYTHONDONTWRITEBYTECODE=1
PY="${PYTHON:-python}"
lock=requirements-serve.txt
[ -f "$lock" ] || { echo "build_package.sh: $lock (numpy and onnxruntime with hashes) is missing" >&2; exit 1; }

work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT

"$PY" b17_release/package.py stage model "$work/model"
"$PY" b17_release/package.py stage rollback "$work/rollback"
"$PY" -m pip install --quiet --disable-pip-version-check --require-hashes --no-deps --no-compile \
  --only-binary=:all: --implementation cp --python-version 3.12 --abi cp312 \
  --platform manylinux2014_x86_64 --platform manylinux_2_27_x86_64 --platform manylinux_2_28_x86_64 \
  --target "$work/model" -r "$lock"
rm -rf "$work/model/bin"

"$PY" b17_release/package.py zip "$work/model" "$out/rl-ds-model.zip"
"$PY" b17_release/package.py zip "$work/rollback" "$out/rl-ds-model-rollback.zip"
