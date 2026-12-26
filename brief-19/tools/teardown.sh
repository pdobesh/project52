#!/usr/bin/env bash
# Clean-up check after the drills of Brief 19: teardown.sh before|after
# It only reads and prints. It never destroys, deletes or changes anything; the owner does that.
# Run by the owner in WSL with a read profile for this one command, for example
#   WSLENV=AWS_PROFILE AWS_PROFILE=<profile> brief-19/tools/teardown.sh before
set -uo pipefail
export LC_ALL=C

aws=${AWS:-aws.exe}
gh=${GH:-gh.exe}
region=eu-north-1
brief=$(cd "$(dirname "$0")/.." && pwd)
mode=${1:-}
[ "$mode" = before ] || [ "$mode" = after ] || { echo "usage: $0 before|after" >&2; exit 2; }

# No account ID in any output.
# The loop catches a second ID after one separator, which the first match has consumed.
mask() { sed -E -e ':a' -e 's/(^|[^0-9])[0-9]{12}([^0-9]|$)/\1<ACCT>\2/' -e 'ta'; }

# Reads with the AWS CLI; sets $reply. 0 found, 1 not found, 2 not verified.
query() {
    if reply=$("$aws" "$@" --region "$region" --output text 2>&1); then
        reply=${reply//$'\r'/}
        [ -n "$reply" ] && [ "$reply" != None ] && return 0
        return 1
    fi
    case $reply in
        *ResourceNotFound*|*ParameterNotFound*|*NoSuchKey*|*NoSuchBucket*) return 1 ;;
    esac
    reply=$(printf '%s' "$reply" | grep -o 'AccessDenied[A-Za-z]*' | head -n1)
    return 2
}

# report <name> <reason it may stay> <aws arguments>
# With $total set, the numbers of all lines are added up: in text output the CLI runs --query once per page.
report() {
    local name=$1 reason=$2 status
    shift 2
    query "$@"
    status=$?
    if [ "$status" -eq 0 ] && [ -n "${total:-}" ]; then
        reply=$(printf '%s\n' "$reply" | awk '$1 != "None" && NF { n = NF; for (i = 1; i <= NF; i++) s[i] += $i }
            END { for (i = 1; i <= n; i++) printf "%s%.0f", (i > 1 ? " " : ""), s[i] }')
        [ -n "$reply" ] || status=1
    fi
    case $status in
        0) printf '%s: found %s (%s)\n' "$name" "$reply" "$reason" | tr '\t' ' ' | mask ;;
        1) printf '%s: nenalezeno\n' "$name" ;;
        *) printf '%s: neověřeno %s\n' "$name" "$reply" | mask ;;
    esac
}

account=$("$aws" sts get-caller-identity --query Account --output text 2>/dev/null | tr -d '\r')
[[ $account =~ ^[0-9]{12}$ ]] || { echo "neověřeno: no AWS identity" >&2; exit 1; }
runs="rl-ds-runs-$account-$region"
registry="rl-ds-registry-$account-$region"

if [ "$mode" = before ]; then
    fail=0
    bad() { echo "FAIL: $*" | mask; fail=1; }

    rows=$(git -C "$brief" show HEAD:brief-19/results/b19-live.ndjson 2>/dev/null)
    count=$(printf '%s' "$rows" | grep -c .)
    # Failed runs and repeats stay in the file, so there may be more than 9 rows.
    eight=$(printf '%s' "$rows" | grep -c '"arm":"live-equals-offline"')
    ninth=$(printf '%s' "$rows" | grep -c '"arm":"switch-off"')
    { [ "$count" -ge 9 ] && [ "$eight" -ge 8 ] && [ "$ninth" -ge 1 ]; } \
        || bad "committed b19-live rows: $eight of at least 8 with the switch on, $ninth of at least 1 with it off"

    # Every committed row has its source under drill/<id>/result/.
    sources=
    if query s3api list-objects-v2 --bucket "$runs" --prefix drill/ \
        --query "Contents[?ends_with(Key, '/result/b19-live.ndjson')].Key"; then
        for key in $reply; do
            # Errors of the CLI can name the bucket, so they are read into a variable and masked.
            if ! body=$("$aws" s3 cp "s3://$runs/$key" - --region "$region" 2>&1); then
                bad "a source object is not readable: $body"
                continue
            fi
            while IFS= read -r line; do
                sources+="$(printf '%s' "$line" | sha256sum | cut -d' ' -f1) "
            done <<< "${body//$'\r'/}"
        done
    else
        bad "the result objects under drill/ are not readable or missing"
    fi
    missing=0
    while IFS= read -r line; do
        [ -z "$line" ] && continue
        case $sources in
            *"$(printf '%s' "$line" | tr -d '\r' | sha256sum | cut -d' ' -f1) "*) ;;
            *) missing=$((missing + 1)) ;;
        esac
    done <<< "$rows"
    [ "$missing" -eq 0 ] || bad "$missing committed rows differ from their source"

    evidence=$(git -C "$brief" ls-tree -r --name-only HEAD -- validation/evidence 2>/dev/null)
    for name in alarm-history-live.json alarm-history-switch-off.json; do
        case $evidence in
            *"$name"*) ;;
            *) bad "$name is not committed under brief-19/validation/evidence/" ;;
        esac
    done

    if query ssm get-parameter --name /rl/ds/monitor/enabled --query Parameter.Value; then
        [ "$reply" = false ] || bad "the switch is not false"
    else
        bad "the switch is not readable"
    fi

    if running=$("$gh" run list --workflow drift-drills.yml --json status \
        --jq '[.[] | select(.status != "completed")] | length' 2>/dev/null); then
        [ "${running//$'\r'/}" = 0 ] || bad "drift-drills.yml is running"
    else
        bad "the runs of drift-drills.yml are not readable"
    fi

    [ "$fail" -eq 0 ] || exit 1
    echo "before: all checks passed."
    echo "Next, by the owner: review the destroy plan (0 to create, 0 to change) and destroy 19-monitor before 16-base."
    exit 0
fi

report "function rl-ds-monitor" "expected gone" lambda list-versions-by-function --function-name rl-ds-monitor \
    --query 'length(Versions)'
report "rule rl-ds-monitor" "expected gone" events describe-rule --name rl-ds-monitor --query Name
report "alarms rl-ds-monitor-*" "expected gone" cloudwatch describe-alarms --alarm-name-prefix rl-ds-monitor- \
    --query 'MetricAlarms[].AlarmName'
report "parameter /rl/ds/monitor/enabled" "expected gone" ssm get-parameter --name /rl/ds/monitor/enabled \
    --query Parameter.Name
report "log group of rl-ds-monitor" "expected gone" logs describe-log-groups \
    --log-group-name-prefix /aws/lambda/rl-ds-monitor --query 'logGroups[].logGroupName'

# Both buckets are versioned: old versions and delete markers count too.
kept="stays until the buckets are emptied with 16-base; the owner decides, deletion cannot be undone"
for entry in "$runs drill/" "$runs monitor/" "$registry packages/19-monitor/"; do
    read -r bucket prefix <<< "$entry"
    total=1 report "$prefix versions, count and bytes" "$kept" s3api list-object-versions --bucket "$bucket" \
        --prefix "$prefix" --query 'Versions && [length(Versions), sum(Versions[].Size)]'
    total=1 report "$prefix delete markers, count" "$kept" s3api list-object-versions --bucket "$bucket" \
        --prefix "$prefix" --query 'DeleteMarkers && length(DeleteMarkers)'
done

report "probe rule" "expected gone" events describe-rule --name rl-ds-probe-monitor --query Name
report "probe alarm" "expected gone" cloudwatch describe-alarms --alarm-name-prefix rl-ds-probe-monitor \
    --query 'MetricAlarms[].AlarmName'
report "probe function rl-ds-probe-lambda" "shared, may belong to Brief 17: report, do not delete" \
    lambda get-function --function-name rl-ds-probe-lambda --query Configuration.FunctionName
report "probe log group" "shared, may belong to Brief 17" logs describe-log-groups \
    --log-group-name-prefix /aws/lambda/rl-ds-probe-lambda --query 'logGroups[].logGroupName'
total=1 report "probe/ versions, count and bytes" "shared prefix of the registry bucket" s3api list-object-versions \
    --bucket "$registry" --prefix probe/ --query 'Versions && [length(Versions), sum(Versions[].Size)]'
report "anomaly detectors in RL/DS" "none expected" cloudwatch describe-anomaly-detectors --namespace RL/DS \
    --query 'AnomalyDetectors[].SingleMetricAnomalyDetector.MetricName'
echo "metrics in RL/DS: cannot be deleted; they expire and cost nothing without new points."
echo "Terraform state object and the roles: kept; the bootstrap of Brief 16 removes the roles."
