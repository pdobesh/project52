#!/usr/bin/env bash
# Installs the locked requirements of one brief: brief-NN/requirements.txt, with hashes and nothing else.
# Brief 19 has no lock of its own: its offline checks need only packages of the lock of Brief 16, which it then gets.
set -euo pipefail

brief="${1:?usage: install.sh <16|17|18|19|20>}"
case "$brief" in
  16 | 17 | 18 | 19 | 20) ;;
  *) echo "install.sh: unknown brief" >&2; exit 2 ;;
esac

root="$(cd "$(dirname "$0")/../.." && pwd)"
requirements="$root/brief-$brief/requirements.txt"
if [ "$brief" = 19 ] && [ ! -f "$requirements" ]; then
  requirements="$root/brief-16/requirements.txt"
fi
if [ -f "$requirements" ]; then
  python -m pip install --disable-pip-version-check --require-hashes --no-deps -r "$requirements"
else
  echo "brief-$brief: no requirements.txt"
fi
