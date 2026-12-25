#!/usr/bin/env bash
# Usage: run_live.sh <pilot|ab|aa|probe> [--resume <run_id>]
# Started by evals-live.yml, which holds the lease and sets the EVALQ_* variables.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
exec "${PYTHON:-python3}" -m evals.run_live "$@"
