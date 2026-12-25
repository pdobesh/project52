#!/usr/bin/env bash
# Optional job of Brief 19, not part of the required check: the whole of stream-v1 rebuilt against its
# manifest (364 files, about 2 GB of temporary disk). Same limits as offline.sh.
# Writes results/detail/heavy-rebuild-v1.json, also after a failed rebuild.
# Then, once the result files of step 13 exist, recomputes them and compares (writes nothing).
#   HEAVY_JOBS  parallel processes of the rebuild, default: all processors
# In WSL: cd /mnt/c/pokusy/project52/brief-19 && PYTHON=~/.venvs/project52/bin/python bash ci/heavy.sh
set -euo pipefail
cd "$(dirname "$0")/.."
export PYTHONPATH="$PWD"
export PYTHONDONTWRITEBYTECODE=1
export OPENBLAS_NUM_THREADS=1

python="${PYTHON:-python}"
jobs="${HEAVY_JOBS:-$(nproc)}"
stream_set=fixtures/labsim/v1/stream-v1
out=results/detail/heavy-rebuild-v1.json

for path in b19_stream/cli.py "$stream_set/manifest.json" "$stream_set/SHA256SUMS"; do
  if [ ! -e "$path" ]; then
    echo "heavy.sh: NOT RUN (no $path)"
    exit 0
  fi
done
# The record carries the commit, so the code that makes the rows has to be that commit.
if [ -n "$(git status --porcelain -- b19_stream "$stream_set")" ]; then
  echo "heavy.sh: b19_stream or $stream_set differ from the commit" >&2
  exit 1
fi

log="$(mktemp)"
trap 'rm -f "$log"' EXIT
started="$(date -u +%Y-%m-%dT%H:%M:%SZ)"
status=0
"$python" -m b19_stream.cli check "$stream_set" --full --jobs "$jobs" >"$log" || status=$?
cat "$log"
ended="$(date -u +%Y-%m-%dT%H:%M:%SZ)"

mkdir -p "$(dirname "$out")"
"$python" - "$log" "$stream_set/manifest.json" "$out" "$(git rev-parse HEAD)" "$started" "$ended" "$status" <<'PY'
import json, sys

log, manifest, out, commit, started, ended, status = sys.argv[1:]
with open(manifest, "rb") as f:
    total = len(json.load(f)["files"])
with open(log, encoding="utf-8") as f:
    mismatched = sum("the rebuild differs" in line for line in f)
ran = status in ("0", "1")  # any other code: the check itself broke, nothing was counted
record = {
    "git_commit": commit,
    "started_at": started,
    "ended_at": ended,
    "files": total,
    "files_equal": total - mismatched if ran else None,
    "files_different": mismatched if ran else None,
    "status": "ok" if status == "0" else "failed",
}
with open(out, "wb") as f:
    f.write((json.dumps(record, sort_keys=True, separators=(",", ":")) + "\n").encode("utf-8"))
print(json.dumps(record, sort_keys=True))
PY

# The result files equal a recomputation of the 150 scored streams. Before step 13 there is none;
# only some of the three is an error that --verify reports.
if [ -e results/b19-control.ndjson ] || [ -e results/b19-drift.ndjson ] ||
  [ -e results/detail/stream-detail-v1.ndjson ]; then
  "$python" -m b19_score.score --verify || status=$?
else
  echo "heavy.sh: verify NOT RUN (no result files)"
fi
exit "$status"
