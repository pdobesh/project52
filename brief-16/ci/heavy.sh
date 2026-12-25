#!/usr/bin/env bash
# Full simulation grid of Brief 16, one shard. Not part of the required check. Same limits as offline.sh.
#   SHARD=k/n   which part, default 1/1; the same command goes on after a stop
#   HEAVY_DIR   folder of the shard files, outside Git
# In WSL: SHARD=1/6 HEAVY_DIR=~/b16-grid PYTHON=~/.venvs/b16/bin/python bash ci/heavy.sh
# When every shard is there: python -m sim merge <folder>/*.ndjson --out <file>
set -euo pipefail
cd "$(dirname "$0")/.."
export PYTHONPATH="$PWD"

python="${PYTHON:-python}"
shard="${SHARD:-1/1}"
folder="${HEAVY_DIR:-${RUNNER_TEMP:-/tmp}/b16-grid}"

# The rows carry the commit, so the code that makes them has to be that commit.
if [ -n "$(git status --porcelain -- sim labsim evalstats requirements.txt)" ]; then
  echo "heavy.sh: sim, labsim, evalstats or requirements.txt differ from the commit" >&2
  exit 1
fi

mkdir -p "$folder"
"$python" -m sim run --shard "$shard" --commit "$(git rev-parse HEAD)" --dir "$folder"
(cd "$folder" && sha256sum -- *.ndjson)
