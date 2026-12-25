#!/usr/bin/env bash
# Offline checks of Brief 17: no AWS, no boto3, no secrets, no AWS_* variables.
# Needs the hashed requirements installed already; it downloads nothing.
set -euo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")/.."

for name in $(compgen -e); do
  case "$name" in AWS_*) unset "$name" ;; esac
done
export PYTHONDONTWRITEBYTECODE=1

PY="${PYTHON:-python3}"

# Unmasked account numbers, pickle or joblib files (by content) and their imports.
"$PY" tools/mask_evidence.py --gate .

"$PY" -m pytest -q
