# Hand-over of Brief 19: owner runbook and `drift-drills.yml`

`drift-drills.yml` in this folder is the source of `.github/workflows/drift-drills.yml`. No drill has run. The logic
is `tools/drill.py`; `tests/test_drill.py` runs it against a fake S3 client. The commands of the open steps
(8 to 14) were checked against the code by reading it. None of them was run.

## State on 2026-12-26

Check again before you act: `git.exe ls-remote origin refs/heads/main` and
`gh.exe run list --repo pdobesh/project52 --limit 8`.

- Done: steps 1 to 7 below. The push, the secret `ACCOUNT_ID`, the tag `plan-b19-v1`, its record, the one
  scoring of `control_b` and `drift`, the rebuild, the drill log and the commit of the results (`1ded01c`,
  on `origin/main`).
- Probe wave 1 of the lab is recorded (`brief-16/handover/probe/`).
- Not done: bootstrap (`trust_confirmed: false` in `brief-16/bootstrap/roles.yaml`), `16-base`, wave 2,
  `19-monitor`, the workflow, the live drills, the teardown.
- The `ci` run of `1ded01c` **failed** in the job `brief-16` (`brief-19` passed). The `terraform` run failed
  too; that is expected while the roles do not exist.

## Open before the order can be finished

| # | Gap | Blocks | Who |
|---|---|---|---|
| 1 | Closed: `ci` on `main` passed on `d1299fa` and `8d0f192` (run list read 2026-12-27) | - | - |
| 2 | Closed: the row of `drift-drills.yml` is in the ADR 0002 of Brief 16 (`25be17c`) | - | - |
| 3 | Probe test `p5-lambda-package` is **not verified**: in wave 2 it ended with `NoSuchKey`, the zip was not uploaded. Memory and timeout of the function are unverified | nothing else | owner, when `rl-ds-operator` can be assumed |
| 4 | `19-monitor` has no way to be destroyed (decision D, step 14) | step 14 | owner, Brief 16 |
| 5 | `rl-ds-operator` cannot be assumed on the owner's computer at the moment. The switch, the alarm reads and the pull need it | steps 11 to 14 | owner |

The row for gap 2:

```text
|`drift-drills.yml`|`drill`|`rl-ds-ci-drill`|`ref:refs/heads/main`|writes `drill/`, reads `monitor/`|
```

## Order

Python is `~/.venvs/b17/bin/python` of the distribution `Ubuntu-24.04`. All commands are WSL bash and start with `cd /mnt/c/pokusy/project52`. Each step ends with what to check;
stop when it does not hold. The security gate runs before every push and before every commit of results,
evidence or workflows.

### 1 to 6. Done

| Step | What | Evidence in the repository |
|---|---|---|
| 1 | Push and CI (`brief-16/docs/runbook-first-push.md`, steps 0 to 5) | `origin/main` |
| 2 | Tag `plan-b19-v1` (`plan/README.md`) | the tag on GitHub |
| 3 | Record of the tag | `validation/plan-tag-v1.json` |
| 4 | Scoring, once. It is **not** run again | `results/b19-control.ndjson` (150 lines), `results/b19-drift.ndjson` (600 lines), `results/detail/scoring-runs-v1.ndjson` |
| 5 | Verify and rebuild | `results/detail/heavy-rebuild-v1.json` (`"status":"ok"`) |
| 6 | Drill log and tables | `fixtures/drill-log/offline-alerts-v1.ndjson`, `README.md` |

To repeat the comparison of the result files, which writes nothing:

```bash
cd /mnt/c/pokusy/project52/brief-19
PYTHONPATH=. OPENBLAS_NUM_THREADS=1 ~/.venvs/b17/bin/python -m b19_score.score --verify
```

Check: "the result files equal the recomputed results".

### 7. Commit of the results and the CI record

The commit is done. Open: `validation/evidence/ci-run.json`, from a **green** run of `ci` (after gap 1).

```bash
cd /mnt/c/pokusy/project52
RUN=$(gh.exe run list --repo pdobesh/project52 --workflow ci.yml --branch main --limit 1 \
  --json databaseId --jq '.[0].databaseId' | tr -d '\r')
gh.exe run view "$RUN" --repo pdobesh/project52 --json databaseId,headSha,conclusion,workflowName,jobs \
  | python3 brief-19/tools/ci_run.py
cat brief-19/validation/evidence/ci-run.json
```

Check: `"conclusion":"success"`, the job `brief-19` included.

### 8. ADR rows and the workflow (owner approves)

1. Brief 16 adds the row of gap 2 to `brief-16/docs/adr/0002-oidc-jobs.md` and is told: file
   `drift-drills.yml`, job `drill`, role `rl-ds-ci-drill`, concurrency group `drift-drills`.
2. `brief-19/docs/adr/0002-eventbridge-rule-and-drill-job.md` is marked accepted (2026-12-26,
   `87a4679`). It is another file than the ADR 0002 of Brief 16.
3. The owner approved the copy on 2026-12-26. It is in `.github/workflows/drift-drills.yml`, byte for byte the file of
   this folder.

Check after the merge: `ci` passes with the job `guards`, and `gh.exe workflow list --repo pdobesh/project52` lists
`drift-drills`. Do not start it yet.

### 9. Probe and bootstrap (owner)

Order and commands: `brief-16/docs/runbook-first-push.md`, steps 7 to 10, and
`brief-16/docs/runbook-probe.md`. Wave 1 is recorded. Then: compare the claims with the trust policies, set
`trust_confirmed: true`, bootstrap (first with `--plan-only`), stack `16-base`, wave 2 (`rl-ds-operator`).

Check: the bootstrap plan has no update or destroy and names `rl-ds-fn-monitor` and `rl-ds-ci-drill`.
Wave 2 has no `NOT DELETED` line.

Test `p5-lambda-package` needs its zip in the registry bucket before wave 2, and the role `rl-ds-fn-probe`.
Without the role, leave it out and run the other tests of this brief with
`--test p2-events-rule --test p3-metric --test p4-alarm`; memory (1,024 MB) and timeout (300 s) of the
function then stay unverified. Build and upload, with a Python 3.12 that has pip:

```bash
cd /mnt/c/pokusy/project52
PYTHON=~/.venvs/b17/bin/python bash brief-19/tools/build_probe_package.sh brief-19/build
account=$(WSLENV=AWS_PROFILE AWS_PROFILE=rl-ds-operator aws.exe sts get-caller-identity \
  --query Account --output text | tr -d '\r')
WSLENV=AWS_PROFILE AWS_PROFILE=rl-ds-operator aws.exe s3api put-object --region eu-north-1 \
  --bucket "rl-ds-registry-$account-eu-north-1" --key probe/19-monitor/probe.zip --body brief-19/build/probe.zip
```

Check: the script prints `sha256=`. After P5 delete every version of `probe/19-monitor/probe.zip`.

The claims of `rl-ds-ci-drill` (probe item `p6`) are only printed by the first run of the workflow, after
the bootstrap. A refused role there means the trust policy has to be corrected.

### 10. Apply of `19-monitor` (owner)

`terraform.yml` already knows the stack: it builds `tools/build_package.sh` twice, passes
`package_sha256` and `plan_sha256`, and asks for approval in `ds`. It runs on every push to `main`; reject
`apply-19-monitor` until `16-base` is applied and wave 2 is done.

```bash
cd /mnt/c/pokusy/project52
gh.exe workflow run terraform.yml --ref main
```

`plan-19-monitor` starts only after `apply-18-decide` was approved, rejected or skipped. Check in the masked
log of `plan-19-monitor` before the approval: `Plan: 11 to add, 0 to change, 0 to destroy` (log group,
function, invoke settings, rule, target, permission, parameter, 4 alarms). Cost: about 0.1 USD for the
brief, at worst 1.7 USD (estimate, `docs/plan/step-11-teardown.md`). After the apply the switch is `false`;
within 20 minutes the log of the function has a `switch-off` line, and the heartbeat alarm going to `ALARM`
is expected.

Save the plan summary (evidence of claim C19-12):

```bash
cd /mnt/c/pokusy/project52
mkdir -p brief-19/validation/evidence
RUN=$(gh.exe run list --repo pdobesh/project52 --workflow terraform.yml --branch main --limit 1 \
  --json databaseId --jq '.[0].databaseId' | tr -d '\r')
gh.exe run view "$RUN" --repo pdobesh/project52 --log | tr -d '\r' | grep -a '^plan-19-monitor' \
  | grep -aE 'will be |Plan: ' | cut -f3- | python3 tools/mask.py \
  > brief-19/validation/evidence/stack-plan-summary.txt
cat brief-19/validation/evidence/stack-plan-summary.txt
```

### The AWS commands in CloudShell (steps 11, 12 and 14)

**Not usable yet.** The owner cannot assume `rl-ds-operator` on their own computer, and assuming it from the
console sign-in was refused on 2026-12-28 (reported by the Brief 16 session). Brief 16 proposes a bootstrap change
that allows it; the owner has not approved it. Until it is applied, start no drill. Nothing below was run.

Sign in to the AWS console as usual, choose region `eu-north-1` and open CloudShell. Once:

```bash
git clone https://github.com/pdobesh/project52.git && cd project52
```

```bash
account=$(aws sts get-caller-identity --query Account --output text)
aws configure set profile.rl-ds-operator.role_arn "arn:aws:iam::$account:role/rl/ds/rl-ds-operator"
aws configure set profile.rl-ds-operator.credential_source EcsContainer
aws configure set profile.rl-ds-operator.region eu-north-1
```

```bash
AWS_PROFILE=rl-ds-operator aws sts get-caller-identity --query Arn --output text 2>&1 | sed -E 's/[0-9]{12}/<ACCT>/g'
```

Check: the last line ends in `assumed-role/rl-ds-operator/...`. Otherwise stop.

The pull needs `boto3` and `jsonschema`. Install the hash-pinned set now, so that a failure shows before the
four-hour round and not after it:

```bash
python3 -m venv ~/b19-venv
~/b19-venv/bin/pip install --require-hashes --no-deps -r brief-16/requirements-live.txt
~/b19-venv/bin/python -c "import boto3, jsonschema" && echo imports-ok
```

Check: `imports-ok`. Otherwise stop (the Python of CloudShell may not be the pinned 3.12).

Then, in the commands of steps 11, 12 and 14:

- run them in `~/project52` of CloudShell, not in `/mnt/c/pokusy/project52`, after `git pull --ff-only`;
- write `AWS_PROFILE=rl-ds-operator aws` where they say `WSLENV=AWS_PROFILE AWS_PROFILE=rl-ds-operator aws.exe`;
- keep every `gh.exe` command (starting, watching and cancelling a run) in WSL;
- for the pull use `~/b19-venv/bin/python` in place of `.venv/Scripts/python.exe`;
- after step 12 pack the files with `tar czf ~/b19-live.tgz brief-19/results brief-19/validation/evidence`,
  download it with "Actions, Download file", unpack it in the root of the repository on your computer, read
  `git status` and `git diff` (it overwrites files of the same name) and delete the archive;
- `teardown.sh before` also calls `gh`, which CloudShell does not have: it does not run there yet. `after` runs
  with `AWS=aws AWS_PROFILE=rl-ds-operator bash brief-19/tools/teardown.sh after`.

### 11. Live drills (owner)

No push to `main` that leads to an apply of `19-monitor`, and no other `drift-drills` run, during the
round. `VALUE` is `true` or `false`.

```bash
cd /mnt/c/pokusy/project52
# A: the switch
WSLENV=AWS_PROFILE AWS_PROFILE=rl-ds-operator aws.exe ssm put-parameter \
  --region eu-north-1 --name /rl/ds/monitor/enabled --overwrite --value VALUE
# B: state of the four alarms
WSLENV=AWS_PROFILE AWS_PROFILE=rl-ds-operator aws.exe cloudwatch describe-alarms \
  --region eu-north-1 --alarm-names rl-ds-monitor-data-drift rl-ds-monitor-prediction-drift \
  rl-ds-monitor-accuracy rl-ds-monitor-heartbeat \
  --query "MetricAlarms[].[AlarmName,StateValue,StateUpdatedTimestamp]" --output text
# C: the round of eight
gh.exe workflow run drift-drills.yml --ref main -f mode=eight
```

1. A with `true`; wait (at most 20 minutes, the heartbeat alarm may take a little longer) until B shows
   `OK` four times. Otherwise start nothing.
2. C. Check the first position: its summary has a row with `"outcome":"correct"` within about an hour.
   With no result after 45 minutes, cancel the run (`gh.exe run cancel <run>`) and read the log before a
   repeat (`gh.exe workflow run drift-drills.yml --ref main -f mode=repeat-one -f position=N`, once per
   position, with a row in `plan/deviations.md` first).
3. The round takes about 4 hours (estimate). Then wait at least 30 minutes until B shows `OK` four times.
4. Save the alarm history (step 12, `NAME=alarm-history-live`) for one drill that alarmed.
5. Ninth run: B shows `OK`, A with `false`, then `S=$(date -u +%Y-%m-%dT%H:%M:%SZ); echo "$S"` and
   `gh.exe workflow run drift-drills.yml --ref main -f mode=switch-off`. The job ends green after about
   50 minutes when no result object appeared.
6. Read the history at S + 90 minutes (step 12, `NAME=alarm-history-switch-off`, and the log). Do not set
   the switch to `true` until 3 hours after the job wrote its index, or the monitor processes the ninth run
   after all.

Check of the ninth run, all four: the row `switch-off` is `correct`; the log has at least two
`switch-off` lines after the index was written; the heartbeat alarm went from `OK` to `ALARM` after S; no
drift alarm changed state after S. A replaced ninth stream is printed by the step "rebuild the stream and
replay it offline" and gets a row in `plan/deviations.md`. A `wrong` or `no_answer` row stays in the table.

### 12. Evidence and results (owner)

Set `START`, `END` (UTC, `2026-01-01T00:00:00Z` form) and `NAME` (`alarm-history-live` or
`alarm-history-switch-off`). Both files are needed by step 14.

```bash
cd /mnt/c/pokusy/project52
mkdir -p brief-19/validation/evidence
{ echo '['; sep=
  for alarm in data-drift prediction-drift accuracy heartbeat; do
    printf '%s' "$sep"; sep=,
    WSLENV=AWS_PROFILE AWS_PROFILE=rl-ds-operator aws.exe cloudwatch describe-alarm-history \
      --region eu-north-1 --alarm-name "rl-ds-monitor-$alarm" --history-item-type StateUpdate \
      --start-date "$START" --end-date "$END" \
      --query "AlarmHistoryItems[].[AlarmName,Timestamp,HistorySummary]" --output json
  done; echo ']'; } | tr -d '\r' | python3 tools/mask.py > "brief-19/validation/evidence/$NAME.json"
python3 -m json.tool "brief-19/validation/evidence/$NAME.json" > /dev/null && echo json-ok
```

The log of the ninth run, times and messages only:

```bash
cd /mnt/c/pokusy/project52
START_MS=$(date -u -d "$S" +%s%3N)
WSLENV=AWS_PROFILE AWS_PROFILE=rl-ds-operator aws.exe logs filter-log-events --region eu-north-1 \
  --log-group-name /aws/lambda/rl-ds-monitor --start-time "$START_MS" --filter-pattern '"switch-off"' \
  --query "events[].[timestamp,message]" --output text | tr -d '\r' | python3 tools/mask.py \
  > brief-19/validation/evidence/monitor-log-switch-off.txt
```

The model-call counter (claim C19-13). `null` means there is no item, so no model call was counted:

```bash
cd /mnt/c/pokusy/project52
WSLENV=AWS_PROFILE AWS_PROFILE=rl-ds-operator aws.exe dynamodb get-item --region eu-north-1 \
  --table-name rl-ds-budget --key '{"budget_id":{"S":"brief-19"}}' --query Item --output json \
  | tr -d '\r' | python3 tools/mask.py > brief-19/validation/evidence/budget-read.txt
cat brief-19/validation/evidence/budget-read.txt
```

Result rows: pull **all drill folders in one call** (repeats and failed runs too), because an existing
result file with other bytes is never overwritten. It needs the `.venv` of
`brief-16/docs/runbook-probe.md`, "Prepare once".

```bash
cd /mnt/c/pokusy/project52
account=$(WSLENV=AWS_PROFILE AWS_PROFILE=rl-ds-operator aws.exe sts get-caller-identity \
  --query Account --output text | tr -d '\r')
prefixes=$(WSLENV=AWS_PROFILE AWS_PROFILE=rl-ds-operator aws.exe s3api list-objects-v2 \
  --region eu-north-1 --bucket "rl-ds-runs-$account-eu-north-1" --prefix drill/ \
  --query "Contents[?ends_with(Key, '/result/b19-live.ndjson')].Key" --output text \
  | tr -d '\r' | tr '\t' '\n' | sed 's|b19-live\.ndjson$||')
echo "$prefixes"
WSLENV=AWS_PROFILE AWS_PROFILE=rl-ds-operator .venv/Scripts/python.exe brief-16/tools/pull_results.py $prefixes
```

Check: `brief-19/results/b19-live.ndjson` has one line per drill (at least 9), with
`brief-19/results/b19-live.source.json` and `brief-19/results/detail/live-detail-v1.ndjson`.

The fifth evidence file of the owner, `validation/evidence/understanding-check.txt` (claim C19-15), holds the
owner's own answers to the five questions of `BRIEF.md`.

### 13. Tables and commit (session)

```bash
cd /mnt/c/pokusy/project52/brief-19
export PYTHONPATH=.
~/.venvs/b17/bin/python -m b19_score.live_table
~/.venvs/b17/bin/python -m b19_score.readme_blocks write
~/.venvs/b17/bin/python -m b19_score.claims_check
```

Check: the table says "k of 8" with "missing 0". The session updates `validation/claims.yaml` to the
evidence, runs the gate and commits by explicit path (`validation/`, `results/`, `README.md`). Push or pull
request on the owner's word. The switch stays `false`.

**The results site.** `brief-16/site/build.py` builds `docs/site/index.html` from `brief-NN/results/*.ndjson`,
and `brief-16/ci/offline.sh` runs it with `--check`. Once `results/b19-live.ndjson` is committed, the check
fails, and with it the job `brief-16`, until the page is regenerated. `docs/site/` belongs to Brief 16: send
that session a message before the push, so that the new page reaches `main` together with the results. It
needs the owner's approval, as every change outside the `brief-NN/` folders. Its command, from the root, with
the Python environment of Brief 16:

```bash
cd /mnt/c/pokusy/project52
PYTHONPATH=brief-16 python brief-16/site/build.py
PYTHONPATH=brief-16 python brief-16/site/build.py --check
```

Check: "docs/site/index.html is current".

### 14. Teardown (owner), before `16-base`

```bash
cd /mnt/c/pokusy/project52
WSLENV=AWS_PROFILE AWS_PROFILE=rl-ds-operator bash brief-19/tools/teardown.sh before
```

Check: `before: all checks passed.` It reads the rows and evidence from `HEAD`, so step 13 is committed.

**Decision D, open:** `terraform.yml` destroys only `20-sandbox` (`stack.sh`, `DESTROYABLE`), and there is
no local profile for a stack. Proposal: Brief 16 adds `19-monitor` to the manual `destroy_stack` input,
with the approval in `ds` and the saved destroy plan. The owner decides; until then nothing is destroyed.
Leave the switch `false`: the stack still runs every 15 minutes and costs little.

After an approved destroy (`Plan: 0 to add, 0 to change, 11 to destroy`):

```bash
cd /mnt/c/pokusy/project52
WSLENV=AWS_PROFILE AWS_PROFILE=rl-ds-operator bash brief-19/tools/teardown.sh after \
  | tee brief-19/validation/evidence/teardown.txt
```

Check: every "expected gone" line says `nenalezeno`. `neověřeno` means a refused read, not absence; read
that item with `tf-admin`. Objects under `drill/`, `monitor/` and `packages/19-monitor/` stay until the
buckets are emptied with `16-base`. The next run of `terraform.yml` plans to create the stack again while
`infra/19-monitor/` is on `main`: reject that apply.

## Differences from `docs/plan/steps-12-15.md` (proposals)

- One tool `tools/drill.py` with `boto3` replaces `b19_score/live.py` and `tools/live_drill.sh`. The job
  installs `brief-16/requirements-live.txt` for it.
- There is no `plan/drill-selection-v1.json`: `drill.py select` computes the positions by a fixed rule.
- A missing result may be answered with `AccessDenied` (ListBucket limited to a prefix); the job then
  lists the key and waits on if it is not there.
- The labels carry the `labelled_at` of `b19_score.delayed_labels` (midnight), the same as offline.
