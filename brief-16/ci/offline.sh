#!/usr/bin/env bash
# The required job of Brief 16, started from brief-16/ by ci/brief_job.py. Needs no network and no account.
# In WSL: cd /mnt/c/pokusy/project52/brief-16 && PYTHON=~/.venvs/b16/bin/python bash ci/offline.sh
set -euo pipefail
cd "$(dirname "$0")/.."
export PYTHONPATH="$PWD"

python="${PYTHON:-python}"
step() {
  printf '\n== %s\n' "$*"
  "$@"
}

# Unit tests, golden cases, leak tests, the guards against planted faults
step "$python" -m pytest -q

# Schemas of results and hand-overs, pinned hashes, leak test over every frozen task set
step "$python" ci/guards.py data

# Frozen sets rebuild from the public seed to the committed hashes
step "$python" -m labsim.build_evalruns --check
step "$python" -m labsim.triage check fixtures/labsim/v1/triage-v1 fixtures/labsim/v1/triage-llm-v1

# Cases that every brief with live calls runs too
step "$python" -m evalqueue.contract

# Small simulation grid: fails when a method misses its coverage or a negative control passes
step "$python" -m sim small

# The committed site is what the result files give
step "$python" site/build.py --check
