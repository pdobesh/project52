#!/usr/bin/env bash
# Builds the reproducible zip of rl-ds-monitor: build_package.sh <out_dir>
# Needs Python 3.12 with pip on Linux x86_64. Downloads only the hash-pinned numpy and scipy wheels.
# Writes <out_dir>/19-monitor.zip and prints its SHA-256; equal bytes need an equal zlib version.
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
mkdir -p "$stage/b19_monitor" "$stage/plan"

# The versions and hashes of the lab, only the two packages of the monitor.
awk '/^[A-Za-z0-9]/ { keep = /^(numpy|scipy)==/ } keep && !/^[ \t]*#/' "$pins" > "$work/requirements.txt"
[ "$(grep -c '^[a-z]*==' "$work/requirements.txt")" -eq 2 ] || { echo "numpy and scipy not both pinned" >&2; exit 1; }
"$python" -m pip install --quiet --disable-pip-version-check --require-hashes --no-deps --no-compile \
    --only-binary=:all: --platform manylinux_2_28_x86_64 --implementation cp --python-version 3.12 --abi cp312 \
    --target "$stage" -r "$work/requirements.txt"

# Only the common function: no scorer, coefficients, baselines or demo (rows already carry pred).
for name in __init__ constants canonical reference detectors monitor handler; do
    cp "$brief/b19_monitor/$name.py" "$stage/b19_monitor/"
done
for name in thresholds-v1 reference-summary-v1; do
    cp "$brief/plan/$name.json" "$stage/plan/"
done

# Prune. No strip: its result depends on the version of binutils.
find "$stage" -depth -type d \( -name tests -o -name __pycache__ \) -exec rm -rf {} +
find "$stage" -type f \( -name '*.pyi' -o -name '*.pyc' \) -delete
rm -rf "$stage/bin"
find "$stage" -path '*.dist-info/*' -type f ! -name METADATA ! -iname '*licen[cs]e*' ! -path '*/licenses/*' -delete
find "$stage" -depth -type d -empty -delete

# Leak check: nothing that knows labels, the injection or the scoring.
# Relative paths: the name of the temporary folder must not decide.
if (cd "$stage" && find b19_monitor plan -type f) | grep -Ei 'label|dgp|inject|manifest|drill|demo|scorer|baselines'; then
    echo "forbidden file in the package" >&2
    exit 1
fi
for name in b19_stream b19_score; do
    [ ! -e "$stage/$name" ] || { echo "forbidden package $name" >&2; exit 1; }
done

"$python" - "$stage" "$out/19-monitor.zip" <<'EOF'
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

# The pruned package must still import. Only meaningful on the platform of the function.
if "$python" -c 'import platform,sys; sys.exit(not (sys.platform == "linux" and platform.machine() == "x86_64" and sys.version_info[:2] == (3, 12)))'; then
    "$python" -m zipfile -e "$out/19-monitor.zip" "$work/unzipped"
    "$python" -I -B -c 'import sys; sys.path.insert(0, sys.argv[1])
import numpy, scipy.stats
from b19_monitor import handler, monitor
process_batch, thresholds, reference = handler._load_monitor()
assert numpy.__file__.startswith(sys.argv[1])' "$work/unzipped"
else
    echo "import check not run: needs Linux x86_64 with Python 3.12" >&2
fi
echo "sha256=$(sha256sum "$out/19-monitor.zip" | cut -d' ' -f1)"
