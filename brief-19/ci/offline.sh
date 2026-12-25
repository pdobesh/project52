#!/usr/bin/env bash
# The required job of Brief 19, started from brief-19/ as `bash ci/offline.sh`. No AWS, no network,
# no installs: the job installs the pinned requirements. The first failure stops the script.
# In WSL: cd /mnt/c/pokusy/project52/brief-19 && PYTHON=~/.venvs/project52/bin/python bash ci/offline.sh
# Only a part named in PENDING may miss its module or input: it is listed as NOT RUN at the end and is
# never a pass. Any other missing file fails the job. Take a name out of PENDING in the commit that adds
# its files.
set -euo pipefail
cd "$(dirname "$0")/.."
export PYTHONPATH="$PWD"
export PYTHONDONTWRITEBYTECODE=1
export OPENBLAS_NUM_THREADS=1

python="${PYTHON:-python}"
not_run=()
PENDING=("analysis plan" "demo on the stub" "claims" "README blocks")

pending() {
  local item
  for item in "${PENDING[@]}"; do
    [ "$item" = "$1" ] && return 0
  done
  return 1
}

step() {
  local name="$1" start=$SECONDS
  shift
  printf '\n== %s\n' "$name"
  "$@"
  printf -- '-- %s: %ss\n' "$name" "$((SECONDS - start))"
}

# when NAME "file file ..." command...: runs the command only when every file exists.
when() {
  local name="$1" needs="$2" path
  shift 2
  for path in $needs; do
    if [ ! -e "$path" ]; then
      if ! pending "$name"; then
        echo "offline.sh: $name: no $path" >&2
        exit 1
      fi
      not_run+=("$name (no $path)")
      return 0
    fi
  done
  step "$name" "$@"
}

sources() {
  find . \( -name build -o -name __pycache__ -o -name .terraform \) -prune -o -type f \( "$@" \) -print
}

environment() {
  # Names only, never a value.
  local names
  names="$(compgen -e | grep '^AWS_' || true)"
  if [ -n "$names" ]; then
    echo "offline.sh: these variables are set: $(echo $names)" >&2
    return 1
  fi
  "$python" - <<'PY'
import importlib.util, sys
if sys.version_info[:2] != (3, 12):
    sys.exit("offline.sh: Python 3.12 is required")
found = [m for m in ("boto3", "botocore") if importlib.util.find_spec(m)]
if found:
    sys.exit("offline.sh: installed but not allowed here: " + ", ".join(found))
PY
}

shell_syntax() {
  local file
  while IFS= read -r file; do
    bash -n "$file"
  done < <(sources -name '*.sh')
}

static_rules() {
  local file bad=0
  while IFS= read -r file; do
    if grep -q $'\r' "$file"; then
      echo "CR line ending: $file" >&2
      bad=1
    fi
  done < <(sources -name '*.py' -o -name '*.sh' -o -name '*.json' -o -name '*.ndjson' \
    -o -name '*.yaml' -o -name '*.tf' -o -name '*.ini' -o -name SHA256SUMS)

  if [ -n "$(sources -name '*.pkl' -o -name '*.pickle' -o -name '*.joblib')" ]; then
    echo "pickle file found" >&2
    bad=1
  fi
  while IFS= read -r file; do
    if grep -nHE '^[[:space:]]*(import|from)[[:space:]]+(pickle|cPickle|joblib|dill|cloudpickle)\b|allow_pickle[[:space:]]*=[[:space:]]*True' "$file" >&2; then
      echo "pickle use: $file" >&2
      bad=1
    fi
  done < <(sources -name '*.py')

  # b19_monitor must not import the generator or the scoring side: tests/test_leak.py, case L1.
  if [ -d b19_stream ] && grep -rnE --include='*.py' '^[[:space:]]*(from|import)[[:space:]]+b19_monitor\b' b19_stream >&2; then
    echo "b19_stream imports b19_monitor" >&2
    bad=1
  fi

  while IFS= read -r file; do
    if grep -nHE 'reserved_concurrent_executions|aws_scheduler_|aws_s3_bucket_notification|resource[[:space:]]+"aws_iam_role"' "$file" >&2; then
      echo "not allowed in this stack: $file" >&2
      bad=1
    fi
  done < <(sources -name '*.tf')
  return "$bad"
}

step "environment" environment
step "shell syntax" shell_syntax
step "static rules" static_rules

# Unit tests, golden cases, scipy comparisons, leak tests L1 to L10, replay. No test collected is a failure.
step "tests" "$python" -m pytest -q

stream_set=fixtures/labsim/v1/stream-v1
stub_set=fixtures/stub
# The sets rebuild to the committed hashes; of stream-v1 the reference and one stream per split and type.
when "stub set" "b19_stream/cli.py $stub_set/manifest.json" "$python" -m b19_stream.cli check "$stub_set"
when "frozen set subset" "b19_stream/cli.py $stream_set/manifest.json $stream_set/SHA256SUMS" \
  "$python" -m b19_stream.cli check "$stream_set"
when "analysis plan" "b19_score/planfile.py plan/analysis-plan-v1.yaml plan/thresholds-v1.json $stream_set/SHA256SUMS" \
  "$python" -m b19_score.planfile check

demo() {
  diff <("$python" -m b19_monitor.demo) tests/golden/demo-output.txt
}
when "demo on the stub" "b19_monitor/demo.py tests/golden/demo-output.txt plan/thresholds-v1.json" demo

# The committed method tables equal a rebuild.
method_tables() {
  "$python" - <<'PY'
import pathlib, sys
from b19_score import tables
if tables.to_bytes(tables.build()) != pathlib.Path("results/detail/method-tables-v1.json").read_bytes():
    sys.exit("offline.sh: the method tables differ from the committed file")
PY
}
when "method tables" "b19_score/tables.py results/detail/method-tables-v1.json" method_tables

# Method tables, claims and README blocks: their modules are checked by pytest above; the commands below
# run when the module exists.
when "claims" "b19_score/claims_check.py validation/claims.yaml" "$python" -m b19_score.claims_check
when "README blocks" "b19_score/readme_blocks.py README.md" "$python" -m b19_score.readme_blocks check

if [ "${#not_run[@]}" -gt 0 ]; then
  printf '\nNOT RUN:\n'
  printf '  %s\n' "${not_run[@]}"
fi
printf '\noffline.sh: done in %ss\n' "$SECONDS"
