#!/usr/bin/env bash
# Removal of the stack 20-sandbox: teardown.sh before|after
# It reads and prints. It never destroys, deletes or changes anything: the owner starts the destroy
# through terraform.yml.
# Run in WSL with a read profile for this one command, for example
#   WSLENV=AWS_PROFILE AWS_PROFILE=<profile> bash brief-20/tools/teardown.sh before
set -uo pipefail
export LC_ALL=C

aws=${AWS_CLI:-aws.exe}
gh=${GH:-gh.exe}
python=${PYTHON:-python3}
region=eu-north-1
brief=$(cd "$(dirname "$0")/.." && pwd)
mode=${1:-}
[ "$mode" = before ] || [ "$mode" = after ] || { echo "usage: $0 before|after" >&2; exit 2; }

if [ "$mode" = after ]; then
    AWS_CLI=$aws "$python" "$brief/tools/leftovers.py"
    exit $?
fi

fail=0
bad() { echo "FAIL: $*"; fail=1; }

if value=$("$aws" ssm get-parameter --region "$region" --name /rl/ds/agent/enabled \
    --query Parameter.Value --output text 2> /dev/null); then
    [ "${value//$'\r'/}" = false ] || bad "the switch is not false"
else
    bad "the switch is not readable"
fi

# While the workflow is only a draft in handover/, GitHub does not know it and has no run of it to list.
if workflows=$("$gh" workflow list --all --limit 200 --json path --jq '.[].path' 2> /dev/null); then
    if ! grep -qxF .github/workflows/sandbox-drills.yml <<< "${workflows//$'\r'/}"; then
        echo "note: sandbox-drills.yml is not installed on GitHub, so there is no run of it to check"
    elif running=$("$gh" run list --workflow sandbox-drills.yml --json status \
        --jq '[.[] | select(.status != "completed")] | length' 2> /dev/null); then
        [ "${running//$'\r'/}" = 0 ] || bad "sandbox-drills.yml is running"
    else
        bad "the runs of sandbox-drills.yml are not readable"
    fi
else
    bad "the workflows on GitHub are not readable"
fi

# The evidence must be in Git before the functions that made it are gone.
if [ -z "$(git -C "$brief" ls-tree -r --name-only HEAD -- results 2> /dev/null)" ]; then
    bad "nothing is committed under brief-20/results/"
elif [ -n "$(git -C "$brief" status --porcelain -- results 2> /dev/null)" ]; then
    bad "brief-20/results/ has changes that are not committed"
fi

[ "$fail" -eq 0 ] || exit 1
cat <<EOF
before: all checks passed.

By the owner: destroy the stack only through terraform.yml, which shows a masked plan and waits for the
approval of the environment ds. Do not destroy it from a local machine.

  gh.exe workflow run terraform.yml --ref main -f destroy_stack=20-sandbox

Read the plan before you approve: 0 to add, 0 to change. Lambda releases its network interfaces up to
20 minutes after the function is gone, and the subnet and security group wait for that. Destroy
20-sandbox before 16-base and before the bootstrap, which holds the roles.

Then: bash brief-20/tools/teardown.sh after
EOF
