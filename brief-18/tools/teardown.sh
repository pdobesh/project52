#!/usr/bin/env bash
# Empty the holdout bucket before the destroy of 18-decide. Only the owner runs this, in WSL, from the root of the checkout:
#
#   WSLENV=AWS_PROFILE AWS_PROFILE=<profile> bash brief-18/tools/teardown.sh
#       read only: how many versions there are
#   WSLENV=AWS_PROFILE AWS_PROFILE=<profile> bash brief-18/tools/teardown.sh --delete-all-versions-of holdout
#       asks once more, then deletes every version and delete marker of the sealed labels, for good
#
# This script does not destroy the stack and does not start Terraform. The owner does that locally afterwards, never CI:
# the commands are in docs/adr/0002-decision-stack-and-oidc-job.md. Then tools/check_leftovers.py shows what is left.
#
# It touches this one bucket and refuses to delete until the holdout score is in brief-18/results/. It prints no
# account ID and no key.
set -euo pipefail

aws="${AWS_CLI:-aws.exe}"
root="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
region=eu-north-1

fail() {
  echo "teardown: $*" >&2
  exit 1
}

delete=no
case "$#:${1:-}:${2:-}" in
  0::) ;;
  2:--delete-all-versions-of:holdout) delete=yes ;;
  *) fail "give nothing, or --delete-all-versions-of holdout" ;;
esac
if [ "$delete" = yes ] && [ ! -s "$root/brief-18/results/holdout-score-v1.json" ]; then
  fail "brief-18/results/holdout-score-v1.json is missing: save the evidence first"
fi

errors="$(mktemp)"
trap 'rm -f "$errors"' EXIT

# Only the error code of the CLI is shown: its message holds the account ID. aws.exe ends its lines with CR LF.
call() {
  local answer
  if ! answer="$("$aws" "$@" --region "$region" --output text 2> "$errors" < /dev/null)"; then
    fail "$1 $2 failed: $(grep -oE '\([A-Za-z0-9]+\)' "$errors" | head -n 1 || true)"
  fi
  printf '%s\n' "${answer//$'\r'/}"
}

account="$(call sts get-caller-identity --query Account)"
[[ "$account" =~ ^[0-9]{12}$ ]] || fail "the account could not be read"
bucket="rl-ds-holdout-$account-$region"

# One line per version: kind, version ID, key. The CLI prints "None" for an empty list.
list() {
  local kind
  for kind in Versions DeleteMarkers; do
    call s3api list-object-versions --bucket "$bucket" --query "$kind[].[VersionId,Key]" |
      awk -v kind="$kind" 'NF >= 2 { print kind "\t" $0 }' || return 1
  done
}

found="$(list)"
versions="$(grep -c '^Versions' <<< "$found" || true)"
markers="$(grep -c '^DeleteMarkers' <<< "$found" || true)"
total=$((versions + markers))
echo "holdout bucket: $versions versions, $markers delete markers"
if [ "$delete" = no ]; then
  echo "Nothing was deleted. To delete all of it for good, add: --delete-all-versions-of holdout"
  exit 0
fi
if [ "$total" -eq 0 ]; then
  echo "The holdout bucket is already empty."
  exit 0
fi

echo "This cannot be undone. To go on, type: delete $total"
read -r answer || answer=""
[ "${answer%$'\r'}" = "delete $total" ] || fail "not confirmed, nothing was deleted"

while IFS=$'\t' read -r _ version key; do
  call s3api delete-object --bucket "$bucket" --key "$key" --version-id "$version" > /dev/null
done <<< "$found"

left="$(list)"
[ -z "$left" ] || fail "something is still in the bucket: run this again"
echo "The holdout bucket is empty. Next: the local destroy, see ADR 0002."
