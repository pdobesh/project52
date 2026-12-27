#!/usr/bin/env bash
# The required job of Brief 20, started from brief-20/ by brief-16/ci/brief_job.py. No AWS, no account.
# In WSL, with the libraries already there:
#   PYTHONPATH=$HOME/.venvs/project52-site PYTHON=python3 SKIP_INSTALL=1 bash ci/offline.sh
# Not here (ci/heavy.sh): tests/grade/test_grade_real.py and the resource drills 7 to 10.
set -euo pipefail
cd "$(dirname "$0")/.."
export PYTHONPATH="$PWD:$PWD/tools:$PWD/../brief-16${PYTHONPATH:+:$PYTHONPATH}"
export PYTHONDONTWRITEBYTECODE=1

python="${PYTHON:-python}"
step() {
  printf '\n== %s\n' "$*"
  "$@"
}
absent() {
  printf '\n== NOT RUN: %s\n' "$*"
}

# boto3 is not in the lock on purpose.
if [ "${SKIP_INSTALL:-}" != 1 ]; then
  step "$python" -m pip install --require-hashes --no-deps -r requirements-dev.txt
fi

step "$python" -c 'import importlib.util, os, sys
found = [m for m in ("boto3", "botocore") if importlib.util.find_spec(m)]
found += [n for n in os.environ if n.startswith("AWS" + "_")]
sys.exit("offline job, but found: " + ", ".join(found) if found else 0)'

if [ -n "$(find . -path ./.scratch -prune -o \( -name '*.pkl' -o -name '*.pickle' -o -name '*.joblib' \) -print)" ]; then
  echo "offline.sh: a pickle file" >&2
  exit 1
fi

# The cases of the live-call contract against the queue of Brief 16, which evals/run_suite.py uses unwrapped
step "$python" -m evalqueue.contract

# Unit, contract, limit, policy, grader and leak tests
step "$python" -m pytest -q -p no:cacheprovider tests --ignore=tests/grade/test_grade_real.py

# What local may run is what is committed; mutants follow from the families; the plan parses
step "$python" -m b20_exec.allowlist --check
step "$python" -m b20_traps.mutate build --check
step "$python" tools/plan_hash.py sha256
if [ -f b20_verify/VERIFIER_LOCK.json ]; then
  step "$python" -m b20_verify.lock --check
else
  absent "verifier lock (b20_verify/VERIFIER_LOCK.json is not written yet)"
fi

# Cheap, so it stands before the long steps and is reached also when one of them fails
if [ -f README.md ]; then
  step "$python" tools/make_tables.py --check
else
  absent "README tables (no README.md yet)"
fi

# Frozen sets rebuild to their hashes, and the recorded scripts reproduce their results
set_dir=fixtures/labsim/v1/analysis-v1
if [ -f "$set_dir/SHA256SUMS" ]; then
  step "$python" -m b20_grade.freeze --check "$set_dir" --fresh fixtures/fresh-v1
else
  absent "frozen task set analysis-v1 (waits for the owner)"
fi
if [ -f results/detail/recorded-scripts.ndjson ]; then
  step "$python" tools/replay.py check --set "$set_dir" --jobs 4
else
  absent "replay (results/detail/recorded-scripts.ndjson is not recorded yet)"
fi

# Nine drills against stand-ins on the loopback interface
step "$python" -m b20_drills.run --backend local --targets stand-in --only 1,2,3,4,5,6,11,12,13
