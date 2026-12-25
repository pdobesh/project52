#!/usr/bin/env bash
# The required job of Brief 18, started from brief-18/ by brief-16/ci/brief_job.py. Needs no network and no account.
# In WSL: cd /mnt/c/pokusy/project52/brief-18 && PYTHON=~/.venvs/b18/bin/python bash ci/offline.sh
set -euo pipefail
cd "$(dirname "$0")/.."
export PYTHONPATH="$PWD" PYTHONDONTWRITEBYTECODE=1

python="${PYTHON:-python}"
step() {
  printf '\n== %s\n' "$*"
  "$@"
}

# Unit tests, golden policies, schemas and leak tests. With B18_OFFLINE, conftest.py first refuses a wrong Python,
# the AWS library, and variables with credentials or a region.
B18_OFFLINE=1 step "$python" -m pytest -q

# The stub rebuilds from its public seed to the committed bytes
step "$python" tools/make_stub.py --check

# The committed planning table is what the code gives (tests/test_sim.py checks the simulation)
step "$python" -m tools.planning_table --check

# The tables of the README are what the committed result files give
step "$python" tools/readme_tables.py --check

# The live-call contract against the queue of Brief 16
if [ -f ../brief-16/evalqueue/contract.py ]; then
  PYTHONPATH=../brief-16 step "$python" -m evalqueue.contract
else
  printf '\n== SKIPPED: brief-16/evalqueue is not in this checkout, so the live-call contract was not checked\n'
fi
