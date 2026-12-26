#!/usr/bin/env bash
# Builds the reproducible zip of the probe function of P5: build_probe_package.sh <out_dir>
# Needs Python 3.12 with pip on Linux x86_64. Downloads only the hash-pinned numpy and scipy wheels
# (none with PIP_NO_INDEX=1 and PIP_FIND_LINKS=<folder with the two wheels>).
# Writes <out_dir>/probe.zip and prints its SHA-256; equal bytes need an equal zlib version.
# Built the same way as build_package.sh, but never uploaded to packages/: probe_handler.py and no b19_*.
set -euo pipefail
export LC_ALL=C PYTHONDONTWRITEBYTECODE=1

[ $# -eq 1 ] || { echo "usage: $0 <out_dir>" >&2; exit 2; }
brief=$(cd "$(dirname "$0")/.." && pwd)
pins="$brief/../brief-16/requirements.txt"
python=${PYTHON:-python3.12}
mkdir -p "$1"
out=$(cd "$1" && pwd)
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
stage="$work/stage"
mkdir -p "$stage"

# The versions and hashes of the lab, only the two packages of the monitor.
awk '/^[A-Za-z0-9]/ { keep = /^(numpy|scipy)==/ } keep && !/^[ \t]*#/' "$pins" > "$work/requirements.txt"
[ "$(grep -c '^[a-z]*==' "$work/requirements.txt")" -eq 2 ] || { echo "numpy and scipy not both pinned" >&2; exit 1; }
"$python" -m pip install --quiet --disable-pip-version-check --require-hashes --no-deps --no-compile \
    --only-binary=:all: --platform manylinux_2_28_x86_64 --implementation cp --python-version 3.12 --abi cp312 \
    --target "$stage" -r "$work/requirements.txt"

cp "$brief/tools/probe_handler.py" "$stage/"

# Prune. No strip: its result depends on the version of binutils.
find "$stage" -depth -type d \( -name tests -o -name __pycache__ \) -exec rm -rf {} +
find "$stage" -type f \( -name '*.pyi' -o -name '*.pyc' \) -delete
rm -rf "$stage/bin"
find "$stage" -path '*.dist-info/*' -type f ! -name METADATA ! -iname '*licen[cs]e*' ! -path '*/licenses/*' -delete
find "$stage" -depth -type d -empty -delete

"$python" - "$stage" "$out/probe.zip" <<'EOF'
import os
import sys
import zipfile
import zlib
from pathlib import Path

stage, target = Path(sys.argv[1]), Path(sys.argv[2])
files = sorted((path.relative_to(stage).as_posix(), path) for path in stage.rglob("*") if path.is_file())
size = sum(path.stat().st_size for _, path in files)
if size > 250 * 1000 * 1000:
    sys.exit(f"unpacked size {size} is above 250 MB")
with zipfile.ZipFile(target, "w") as archive:
    for name, path in files:
        info = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
        info.create_system = 3
        mode = 0o755 if name.endswith(".so") or ".so." in name else 0o644
        info.external_attr = (0o100000 | mode) << 16
        archive.writestr(info, path.read_bytes(), zipfile.ZIP_DEFLATED, 9)
print(f"unpacked_bytes={size} zip_bytes={os.path.getsize(target)} zlib={zlib.ZLIB_RUNTIME_VERSION}")
EOF

# The pruned package must still run. Only meaningful on the platform of the function.
if "$python" -c 'import platform,sys; sys.exit(not (sys.platform == "linux" and platform.machine() == "x86_64" and sys.version_info[:2] == (3, 12)))'; then
    "$python" -m zipfile -e "$out/probe.zip" "$work/unzipped"
    "$python" -I -B -c 'import sys; sys.path.insert(0, sys.argv[1])
import probe_handler, numpy
assert numpy.__file__.startswith(sys.argv[1])
report = probe_handler.lambda_handler({}, None)
assert report["tests"] == 720' "$work/unzipped"
else
    echo "run check not run: needs Linux x86_64 with Python 3.12" >&2
fi
echo "sha256=$(sha256sum "$out/probe.zip" | cut -d' ' -f1)"
