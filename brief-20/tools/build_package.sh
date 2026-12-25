#!/usr/bin/env bash
# Builds the two zips of the stack 20-sandbox: build_package.sh <out_dir>
# Writes <out_dir>/sandbox.zip and <out_dir>/analyst.zip and prints their SHA-256.
# Needs Python 3.12 with pip on Linux x86_64. Downloads only hash-pinned wheels.
# Equal bytes need equal versions of zlib and of strip.
set -euo pipefail
export LC_ALL=C PYTHONDONTWRITEBYTECODE=1

[ $# -eq 1 ] || { echo "usage: $0 <out_dir>" >&2; exit 2; }
brief=$(cd "$(dirname "$0")/.." && pwd)
python=${PYTHON:-python3.12}
command -v "$python" > /dev/null || python=python
mkdir -p "$1"
out=$(cd "$1" && pwd)
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT

wheels() { # <requirements> <target>
    "$python" -m pip install --quiet --disable-pip-version-check --require-hashes --no-deps --no-compile \
        --only-binary=:all: --platform manylinux_2_28_x86_64 --platform manylinux_2_17_x86_64 \
        --platform manylinux2014_x86_64 --implementation cp --python-version 3.12 --abi cp312 \
        --target "$2" -r "$1"
}

prune() { # <stage>: what the function never reads. statsmodels/datasets stays.
    find "$1" -depth -type d \( -name tests -o -name __pycache__ \) -exec rm -rf {} +
    find "$1" -type f \( -name '*.pyi' -o -name '*.pyc' \) -delete
    rm -rf "$1/bin"
    find "$1" -path '*.dist-info/*' -type f ! -name METADATA ! -iname '*licen[cs]e*' ! -path '*/licenses/*' -delete
    if command -v strip > /dev/null; then
        find "$1" -type f \( -name '*.so' -o -name '*.so.*' \) -exec strip --strip-debug {} +
    else
        echo "strip not found: the libraries keep their symbols" >&2
    fi
    find "$1" -depth -type d -empty -delete
}

own() { # <kind> <stage>: the files of this brief, one by one, never a folder
    local source target
    while IFS=$'\t' read -r source target; do
        mkdir -p "$2/$(dirname "$target")"
        cp "$brief/$source" "$2/$target"
    done < <("$python" "$brief/tools/package_check.py" list "$1" | tr -d '\r')
}

wheels "$brief/requirements.txt" "$work/sandbox"
wheels "$brief/tools/requirements-analyst.txt" "$work/analyst"
prune "$work/sandbox"
prune "$work/analyst"
own sandbox "$work/sandbox"
own analyst "$work/analyst"
# The fresh tables are generated with the libraries that the sandbox gets.
PYTHONPATH="$work/sandbox:$brief" "$python" "$brief/tools/stage_sets.py" "$work/analyst/sets"

for name in sandbox analyst; do
    "$python" "$brief/tools/package_check.py" check "$name" "$work/$name"
done

# The pruned packages must still work. Only meaningful on the platform of the functions.
if "$python" -c 'import platform,sys; sys.exit(not (sys.platform == "linux" and platform.machine() == "x86_64" and sys.version_info[:2] == (3, 12)))'; then
    PYTHONPATH="$work/sandbox" "$python" -S -B -P - "$work/sandbox" <<'EOF'
import hashlib
import sys

import numpy, pandas, scipy.stats, statsmodels.api
assert numpy.__file__.startswith(sys.argv[1])
import runner
from b20_exec import lambda_sandbox

code = ("import b20_rt, numpy, pandas, scipy.stats, statsmodels.api\n"
        "b20_rt.emit(answer=int(b20_rt.load_table('t')['x'].sum()))\n")
text = "x\n1\n2\n"
table = {"name": "t", "csv": text, "sha256": hashlib.sha256(text.encode()).hexdigest(), "bytes": len(text), "rows": 2}
answer = runner.run({"exec_id": "0" * 16, "code": code, "tables": [table], "seeds": [1],
                     "limits": dict(runner.CAPS)}, profile="ci")
assert answer["exit_status"] == "ok" and answer["result_vars"]["answer"] == 3, answer["exit_status"]
EOF
    PYTHONPATH="$work/analyst" "$python" -S -B -P -c 'import sys
import boto3, jsonschema
from b20_exec import lambda_analyst, manifest
assert lambda_analyst.__file__.startswith(sys.argv[1]) and boto3.__file__.startswith(sys.argv[1])
assert len(lambda_analyst._runner().CAPS) == 7
manifest._validator()' "$work/analyst"
else
    echo "import check not run: needs Linux x86_64 with Python 3.12" >&2
fi

for name in sandbox analyst; do
    "$python" "$brief/tools/package_check.py" zip "$work/$name" "$out/$name.zip"
done
