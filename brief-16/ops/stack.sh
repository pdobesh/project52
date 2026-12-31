#!/usr/bin/env bash
# The Terraform steps of terraform.yml, one stack at a time. Never by hand.
#
#   bash brief-16/ops/stack.sh deployed          the stacks that exist, as a JSON list
#   bash brief-16/ops/stack.sh folder <stack>    its folder
#   bash brief-16/ops/stack.sh init|plan|apply <stack>
#   bash brief-16/ops/stack.sh plan-destroy <stack>  17-serve, 19-monitor or 20-sandbox: a saved plan that removes it
#
# init, plan and apply write to $RUNNER_TEMP/tf.log, because the output holds the account ID. The workflow shows that
# file through tools/mask.py.
set -euo pipefail

root="${STACKS_ROOT:-$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)}"

# In the order of deployment. The bootstrap is not here on purpose: only the owner applies it, from the own machine.
readonly STACKS="16-base 17-serve 18-decide 19-monitor 20-sandbox"
# The owner allowed these only. 16-base holds the results of everybody and is removed by hand (README.md). So is
# 18-decide: no CI role may delete the read counter and the sealed labels (brief-18/docs/adr/0002).
readonly DESTROYABLE="17-serve 19-monitor 20-sandbox"
# Finished for good: an ordinary plan has no changes, so a later run does not create the stack again.
readonly RETIRED="17-serve 18-decide 19-monitor 20-sandbox"

fail() {
  echo "stack.sh: $*" >&2
  exit 1
}

folder_of() {
  case " $STACKS " in
    *" $1 "*) echo "brief-${1%%-*}/infra/$1" ;;
    *) fail "unknown stack '$1'" ;;
  esac
}

exists() { compgen -G "$root/$(folder_of "$1")/*.tf" > /dev/null; }

deployed() {
  local name list=""
  for name in $STACKS; do
    if exists "$name"; then list="$list${list:+,}\"$name\""; fi
  done
  echo "[$list]"
}

init() {
  terraform -chdir="$root/$(folder_of "$1")" init -input=false -no-color -lockfile=readonly \
    -backend-config="bucket=tfstate-${MASK_ACCOUNT_ID:?tools/oidc_env.sh sets it}-eu-north-1" \
    -backend-config="key=project52/brief-${1%%-*}/$1/terraform.tfstate" \
    -backend-config="region=eu-north-1" -backend-config="encrypt=true" -backend-config="use_lockfile=true" \
    >> "$RUNNER_TEMP/tf.log" 2>&1 || fail "the init of $1 failed; a later step shows the masked output"
}

# -lock=false: a plan writes no state, and the plan role may not write the lock. If the state changes before the apply,
# Terraform refuses the saved plan as stale.
plan() { # $1: stack, $2: -destroy or nothing
  local code=0
  local -a inputs=()
  if [ -n "${2:-}" ]; then
    inputs+=("$2")
  elif [[ " $RETIRED " == *" $1 "* ]]; then
    echo "$1 is retired: no plan" | tee -a "$RUNNER_TEMP/tf.log"
    echo "changes=false" >> "$GITHUB_OUTPUT"
    return 0
  fi
  if [ -f "$RUNNER_TEMP/packages.tfvars.json" ]; then inputs+=(-var-file="$RUNNER_TEMP/packages.tfvars.json"); fi
  terraform -chdir="$root/$(folder_of "$1")" plan -input=false -no-color -lock=false -detailed-exitcode \
    "${inputs[@]}" -out="$RUNNER_TEMP/tfplan" >> "$RUNNER_TEMP/tf.log" 2>&1 || code=$?
  case "$code" in
    0) echo "changes=false" >> "$GITHUB_OUTPUT" ;;
    2) echo "changes=true" >> "$GITHUB_OUTPUT" ;;
    *) fail "the plan of $1 failed; a later step shows the masked output" ;;
  esac
}

plan_destroy() {
  [[ " $DESTROYABLE " == *" $1 "* ]] || fail "only $DESTROYABLE may be destroyed here"
  plan "$1" -destroy
}

# The saved plan and nothing else.
apply() {
  terraform -chdir="$root/$(folder_of "$1")" apply -input=false -no-color "$RUNNER_TEMP/tfplan" \
    >> "$RUNNER_TEMP/tf.log" 2>&1 || fail "the apply of $1 failed; a later step shows the masked output"
}

command="${1:-}"
case "$command" in
  deployed) deployed ;;
  folder | init | plan | plan-destroy | apply)
    [ "$#" -eq 2 ] || fail "$command needs one stack"
    folder="$(folder_of "$2")"
    if [ "$command" = folder ]; then echo "$folder"; exit 0; fi
    exists "$2" || fail "the stack $2 does not exist yet"
    "${command/-/_}" "$2"
    ;;
  *) fail "give deployed, folder, init, plan, plan-destroy or apply" ;;
esac
