#!/usr/bin/env bash
# Give one GitHub Actions job temporary AWS credentials through OIDC. The only file that touches the ID token.
#
#     - env:
#         ACCOUNT_ID: ${{ secrets.ACCOUNT_ID }}
#       run: bash tools/oidc_env.sh rl-ds-ci-plan            one hour
#       run: bash tools/oidc_env.sh rl-ds-ci-eval 21600      the queue, up to six hours
#       run: bash tools/oidc_env.sh --claims-only            prints the claims, assumes no role
#
# 1. Asks GitHub for an ID token with the audience sts.amazonaws.com. The token never appears in a process list.
# 2. Prints, masked, the claims that the trust policy checks: they explain a refused role.
# 3. Assumes the role once, for the given number of seconds (3600 without one), and keeps the credentials in a file with mode 600 below $RUNNER_TEMP.
#    Later steps find it through variables in $GITHUB_ENV. No secret value goes into the environment.
#
# Why not hand the token file itself to the later steps, as in Briefs 5b and 7: the token is valid for minutes only,
# and every Python or Terraform process would have to assume the role again. A step that starts after a long one
# would fail. The price: nothing renews the session, so a job must end before the session does.
set +x
set -euo pipefail

readonly REGION="eu-north-1"
readonly AUDIENCE="sts.amazonaws.com"
# The exact roles, never a pattern. ds-interfaces-v1.md, section 3, says which workflow may use which one.
readonly ROLES="rl-ds-ci-plan rl-ds-ci-apply rl-ds-ci-eval rl-ds-ci-train rl-ds-ci-release rl-ds-ci-holdout rl-ds-ci-drill rl-ds-ci-sandbox"
# The only role whose maximum session is longer than one hour (docs/lab-settings.md).
readonly LONG_ROLE="rl-ds-ci-eval"
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

fail() {
  echo "oidc_env: $*" >&2
  exit 1
}

claims_only=no
if [ "$#" -eq 1 ] && [ "$1" = "--claims-only" ]; then claims_only=yes; fi
if [ "$claims_only" = no ]; then
  role="${1:-}"
  seconds="${2:-3600}"
  known=no
  for allowed in $ROLES; do
    if [ "$role" = "$allowed" ]; then known=yes; fi
  done
  if [ "$known" != yes ] || [ "$#" -gt 2 ]; then
    echo "oidc_env: give one role of: $ROLES, and optionally the session length in seconds; or only --claims-only" >&2
    exit 2
  fi
  longest=3600
  if [ "$role" = "$LONG_ROLE" ]; then longest=21600; fi
  if ! [[ "$seconds" =~ ^[1-9][0-9]{2,4}$ ]] || [ "$seconds" -lt 900 ] || [ "$seconds" -gt "$longest" ]; then
    echo "oidc_env: the session of $role lasts 900 to $longest seconds" >&2
    exit 2
  fi
fi

# Never print ACCOUNT_ID, not even in an error.
[[ "${ACCOUNT_ID:-}" =~ ^[0-9]{12}$ ]] || fail "ACCOUNT_ID is empty or not 12 digits: pass the secret in the env of the step"
if [ -z "${ACTIONS_ID_TOKEN_REQUEST_URL:-}" ] || [ -z "${ACTIONS_ID_TOKEN_REQUEST_TOKEN:-}" ]; then
  fail "no ID token: the job needs 'id-token: write', and a pull request from a fork never gets one"
fi
for name in RUNNER_TEMP GITHUB_ENV GITHUB_RUN_ID GITHUB_RUN_ATTEMPT; do
  [ -n "${!name:-}" ] || fail "$name is not set: run this in a GitHub Actions job"
done
[[ "$GITHUB_RUN_ID" =~ ^[0-9]+$ && "$GITHUB_RUN_ATTEMPT" =~ ^[0-9]+$ ]] || fail "unexpected run ID or attempt"
# These would win over the role.
for name in AWS_ACCESS_KEY_ID AWS_SECRET_ACCESS_KEY AWS_SESSION_TOKEN AWS_PROFILE; do
  [ -z "${!name:-}" ] || fail "$name is set in this job: GitHub holds no AWS credential"
done

umask 077
dir="$RUNNER_TEMP/oidc"
mkdir -p "$dir"
credentials="$dir/credentials"
trap 'rm -f "$dir"/token.json "$dir"/token.jwt "$dir"/claims.txt "$dir"/session.json "$dir"/error.txt' EXIT

printf 'Authorization: bearer %s\n' "$ACTIONS_ID_TOKEN_REQUEST_TOKEN" |
  curl -fsS --proto '=https' --tlsv1.2 --retry 3 --max-time 30 -H @- -o "$dir/token.json" \
    "${ACTIONS_ID_TOKEN_REQUEST_URL}&audience=${AUDIENCE}" ||
  fail "the ID token request failed"

python3 - "$dir" << 'PY'
import base64
import json
import re
import sys
from pathlib import Path

folder = Path(sys.argv[1])
# Public facts about the repository and the run. Never the signature or the unique ID of the token.
SHOWN = ("sub", "aud", "event_name", "ref", "environment", "workflow", "workflow_ref", "job_workflow_ref")
token = json.loads((folder / "token.json").read_text(encoding="utf-8")).get("value", "")
if not isinstance(token, str) or not re.fullmatch(r"[A-Za-z0-9_-]+(?:\.[A-Za-z0-9_-]+){2}", token):
    sys.exit("oidc_env: the token service returned no usable token")
print(f"::add-mask::{token}", flush=True)
(folder / "token.jwt").write_text(token, encoding="ascii")
part = token.split(".")[1]
claims = json.loads(base64.urlsafe_b64decode(part + "=" * (-len(part) % 4)))
lines = ["ID token claims:"] + [f"  {name} = {claims[name]}" for name in SHOWN if name in claims]
(folder / "claims.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
PY
export MASK_ACCOUNT_ID="$ACCOUNT_ID"
python3 "$here/mask.py" "$dir/claims.txt"
if [ "$claims_only" = yes ]; then
  echo "oidc_env: claims only, no role was assumed"
  exit 0
fi

if ! aws sts assume-role-with-web-identity --region "$REGION" --output json --duration-seconds "$seconds" \
  --role-arn "arn:aws:iam::${ACCOUNT_ID}:role/rl/ds/${role}" \
  --role-session-name "gha-${GITHUB_RUN_ID}-${GITHUB_RUN_ATTEMPT}" \
  --web-identity-token "file://$dir/token.jwt" > "$dir/session.json" 2> "$dir/error.txt"; then
  echo "oidc_env: AWS refused the role $role:" >&2
  python3 "$here/mask.py" "$dir/error.txt" >&2
  exit 1
fi

python3 - "$dir/session.json" "$credentials" << 'PY'
import json
import os
import sys

with open(sys.argv[1], encoding="utf-8") as file:
    session = json.load(file)["Credentials"]
for value in (session["SecretAccessKey"], session["SessionToken"]):
    print(f"::add-mask::{value}", flush=True)
with os.fdopen(os.open(sys.argv[2], os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="ascii") as file:
    file.write(
        "[default]\n"
        f"aws_access_key_id = {session['AccessKeyId']}\n"
        f"aws_secret_access_key = {session['SecretAccessKey']}\n"
        f"aws_session_token = {session['SessionToken']}\n"
    )
PY

{
  printf 'AWS_SHARED_CREDENTIALS_FILE=%s\n' "$credentials"
  printf 'AWS_REGION=%s\n' "$REGION"
  printf 'AWS_DEFAULT_REGION=%s\n' "$REGION"
  printf 'MASK_ACCOUNT_ID=%s\n' "$ACCOUNT_ID"
} >> "$GITHUB_ENV"
echo "oidc_env: the later steps of this job use $role, for at most $seconds seconds"
