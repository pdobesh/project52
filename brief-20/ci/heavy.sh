#!/usr/bin/env bash
# The optional job of Brief 20: the slow grader test and the resource drills 7 to 10. Same limits as
# offline.sh. Drills 7 to 10 run only on a disposable CI runner (b20_drills.run refuses elsewhere).
#   HEAVY_DIR   folder of the drill lines; they are committed to results/detail/drills-local-heavy.ndjson
set -euo pipefail
cd "$(dirname "$0")/.."
export PYTHONPATH="$PWD:$PWD/tools:$PWD/../brief-16${PYTHONPATH:+:$PYTHONPATH}"
export PYTHONDONTWRITEBYTECODE=1

python="${PYTHON:-python}"
folder="${HEAVY_DIR:-${RUNNER_TEMP:-/tmp}/b20-heavy}"
if [ "${SKIP_INSTALL:-}" != 1 ]; then
  "$python" -m pip install --require-hashes --no-deps -r requirements-dev.txt
fi

failed=0
printf '\n== grader test on the committed families\n'
"$python" -m pytest -q -p no:cacheprovider tests/grade/test_grade_real.py || failed=1

# A drill line gets plan_sha256 only when the plan equals the tagged one, and the checkout of the job has
# no tags. The repository is public, so the fetch needs no token.
tag=plan-b20-v1
printf '\n== tag %s\n' "$tag"
if git rev-parse -q --verify "refs/tags/$tag" >/dev/null; then
  echo "already here"
elif ! GIT_TERMINAL_PROMPT=0 git fetch --no-tags origin "refs/tags/$tag:refs/tags/$tag"; then
  echo "heavy.sh: NOT fetched: $tag; the drill lines get plan_sha256 null"
fi

# The lines carry the commit; they are printed also after a failure.
printf '\n== resource drills\n'
mkdir -p "$folder"
out="$folder/drills-local-heavy.ndjson"
"$python" -m b20_drills.run --backend local --only 7,8,9,10 --out "$out" || failed=1
if [ -f "$out" ]; then
  cat "$out"
fi
exit "$failed"
