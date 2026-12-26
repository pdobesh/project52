# Hand-over of Brief 19: owner runbook and `drift-drills.yml`

`drift-drills.yml` in this folder is a proposal. Nothing under `.github/` was created, and nothing ran on
AWS or GitHub. The logic is `tools/drill.py`; `tests/test_drill.py` runs it against a fake S3 client.
The commands below were checked against the code by reading it. None of them was run.

## Open before the order can be finished

| # | Gap | Blocks | Who |
|---|---|---|---|
| 2 | `brief-16/ci/guards.py` accepts `id-token: write` only for jobs in the table of `brief-16/docs/adr/0002-oidc-jobs.md`. It needs the row `drift-drills.yml`, `drill`, or the required check fails | step 8 | Brief 16 |
| 3 | Probe test `p5-lambda-package` needs a zip with `probe_handler.py`. The planned `tools/probe_handler.py` and `tools/build_probe_package.sh` do not exist, and `19-monitor.zip` has no such handler | step 9, part of wave 2 | this brief |
| 4 | `19-monitor` has no way to be destroyed (decision D below) | step 14 | owner, Brief 16 |

## Order

All commands are WSL bash and start with `cd /mnt/c/pokusy/project52`. Each step ends with what to check;
stop when it does not hold. The security gate runs before every push and before every commit of results,
evidence or workflows.

### 1. Push and CI (owner)

The first push, the environments, the settings and the secret `ACCOUNT_ID` are
`brief-16/docs/runbook-first-push.md`, steps 0 to 5. A push of `main` publishes the commits of every
session.

```bash
cd /mnt/c/pokusy/project52
git.exe push origin main
gh.exe run list --repo pdobesh/project52 --limit 5
```

Check: the run `ci` passes, the job `brief-19` included. No apply job was approved.

### 2. Plan tag (owner)

See `plan/README.md`, "Tag". Check: `plan_sha256` in the tag message equals the printed hash, and the tag
is on GitHub.

### 3. Record of the tag (this brief's session)

```bash
cd /mnt/c/pokusy/project52/brief-19
PYTHONPATH=. ~/.venvs/project52/bin/python -m b19_score.tag_record
```

Check: `validation/plan-tag-v1.json` holds `tag`, `commit`, `tagged_at`, `plan_sha256`, and no name or
address. It is not overwritten by a second run.

### 4. Scoring of `control_b` and `drift`, once (owner, or the session on the owner's word)

Code, plan and fixtures must equal `HEAD`, so score before step 6 writes into `fixtures/`.

```bash
cd /mnt/c/pokusy/project52/brief-19
git status --porcelain -- b19_stream b19_monitor b19_score plan fixtures
PYTHONPATH=. OPENBLAS_NUM_THREADS=1 ~/.venvs/project52/bin/python -m b19_score.score
```

Check: the first command prints nothing. The second prints a `run_id`, and `results/b19-control.ndjson`
(150 lines), `results/b19-drift.ndjson` (600 lines), `results/detail/stream-detail-v1.ndjson` and
`results/detail/scoring-runs-v1.ndjson` (`started`, `finished`) exist. A failed attempt stays in the last
file. Result files are never deleted or edited to score again.

### 5. Verify and rebuild

```bash
cd /mnt/c/pokusy/project52/brief-19
PYTHON=~/.venvs/project52/bin/python bash ci/heavy.sh
```

Check: `results/detail/heavy-rebuild-v1.json` has `"status":"ok"`, and the output ends the verify with
"the result files equal the recomputed results". To verify alone:
`PYTHONPATH=. ~/.venvs/project52/bin/python -m b19_score.score --verify`.

### 6. Drill log and tables (session)

```bash
cd /mnt/c/pokusy/project52/brief-19
export PYTHONPATH=.
~/.venvs/project52/bin/python -m b19_score.drill_log
~/.venvs/project52/bin/python -m b19_score.figures
~/.venvs/project52/bin/python -m b19_score.readme_blocks write
~/.venvs/project52/bin/python -m b19_score.claims_check
PYTHON=~/.venvs/project52/bin/python bash ci/offline.sh
```

Check: `fixtures/drill-log/offline-alerts-v1.ndjson` exists, the claim statuses match the evidence, and
`offline.sh` ends with `done`.

### 7. Commit of the results

The session commits by explicit path, after the gate: `validation/`, `results/`, `fixtures/drill-log/`,
`README.md`. Before the ruleset `main-protection` the owner then pushes `main`; after it the change goes
by the brief's own branch and a pull request, merged by rebase on the owner's word. Check: `ci` passes.

### 8. ADR 0002 and the workflow (owner approves)

Gap 2 is closed. The owner accepts `docs/adr/0002-eventbridge-rule-and-drill-job.md` (status and
date) and approves `drift-drills.yml`, which lies outside `brief-19/` once copied to
`.github/workflows/`. Brief 16 is told: file `drift-drills.yml`, job `drill`, role `rl-ds-ci-drill`,
concurrency group `drift-drills`. The gate passes, then commit, pull request or push.

Check: `ci` passes with the job `guards`, and `drift-drills` is listed by
`gh.exe workflow list --repo pdobesh/project52`. Do not start it yet.

### 9. Probe and bootstrap (owner)

Order and commands: `brief-16/docs/runbook-first-push.md`, steps 6 to 10, and
`brief-16/docs/runbook-probe.md`. In short: wave 1 (`tf-admin`), bootstrap with
`tools/apply.py bootstrap --profile tf-admin` (first with `--plan-only`), stack `16-base`, then wave 2
(`rl-ds-operator`).

Check: the bootstrap plan has no update or destroy and names `rl-ds-fn-monitor` and `rl-ds-ci-drill`.
Wave 2 has no `NOT DELETED` line. Until gap 3 is closed, `p5-lambda-package` of Brief 19 is not run, so
memory (1,024 MB) and timeout (300 s) of the function are not verified.

The claims of `rl-ds-ci-drill` (probe item `p6`) are only printed by the first run of the workflow, after
the bootstrap. A refused role there means the trust policy has to be corrected.

### 10. Apply of `19-monitor` (owner)

`terraform.yml` already knows the stack: it builds `tools/build_package.sh` twice, passes
`package_sha256` and `plan_sha256`, and asks for approval in `ds`. It runs on every push to `main`; reject
`apply-19-monitor` until steps 2, 9 and `16-base` are done.

```bash
cd /mnt/c/pokusy/project52
gh.exe workflow run terraform.yml --ref main
```

Check in the masked log of `plan-19-monitor` before the approval: 11 to create, 0 to change, 0 to destroy
(log group, function, invoke settings, rule, target, permission, parameter, 4 alarms). Cost: about
0.1 USD for the brief, at worst 1.7 USD (estimate, `docs/plan/step-11-teardown.md`). After the apply the
switch is `false`; within 20 minutes the log has a `switch-off` line, and the heartbeat alarm going to
`ALARM` is expected.

### 11. Live drills (owner)

No apply of `19-monitor` and no other `drift-drills` run during the round. `VALUE` is `true` or `false`.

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

1. A with `true`; wait (at most 20 minutes) until B shows `OK` four times. Otherwise start nothing.
2. C. Check the first position: its summary has a row with `"outcome":"correct"` within about an hour.
   With no result after 45 minutes, cancel the run and read the log before a repeat
   (`-f mode=repeat-one -f position=N`, once per position, with a row in `plan/deviations.md` first).
3. The round takes about 4 hours (estimate). Then wait at least 30 minutes until B shows `OK` four times.
4. Save the alarm history (step 12) for one drill that alarmed.
5. Ninth run: B shows `OK`, A with `false`, note the time S in UTC, then
   `gh.exe workflow run drift-drills.yml --ref main -f mode=switch-off`. The job ends green after about
   50 minutes when no result object appeared.
6. Read the history at S + 90 minutes. Do not set the switch to `true` until 3 hours after the job wrote
   its index, or the monitor processes the ninth run after all.

Check of the ninth run, all four: the row `switch-off` is `correct`; the log has at least two
`switch-off` lines after the index was written; the heartbeat alarm went from `OK` to `ALARM` after S; no
drift alarm changed state after S. A replaced ninth stream is printed by the job and gets a row in
`plan/deviations.md`. A `wrong` or `no_answer` row stays in the table.

### 12. Evidence and results

Set `START`, `END` (UTC, `2026-01-01T00:00:00Z` form) and `NAME` (`alarm-history-live` or
`alarm-history-switch-off`).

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
```

The log of the ninth run, times and messages only (`START_MS` is S in epoch milliseconds):

```bash
cd /mnt/c/pokusy/project52
WSLENV=AWS_PROFILE AWS_PROFILE=rl-ds-operator aws.exe logs filter-log-events --region eu-north-1 \
  --log-group-name /aws/lambda/rl-ds-monitor --start-time "$START_MS" --filter-pattern '"switch-off"' \
  --query "events[].[timestamp,message]" --output text | tr -d '\r' | python3 tools/mask.py \
  > brief-19/validation/evidence/monitor-log-switch-off.txt
```

Result rows: list the drill folders, then pull **all of them in one call** (repeats and failed runs too),
because an existing result file with other bytes is never overwritten. It needs the `.venv` of
`brief-16/docs/runbook-probe.md`, "Prepare once".

```bash
cd /mnt/c/pokusy/project52
account=$(WSLENV=AWS_PROFILE AWS_PROFILE=rl-ds-operator aws.exe sts get-caller-identity \
  --query Account --output text | tr -d '\r')
WSLENV=AWS_PROFILE AWS_PROFILE=rl-ds-operator aws.exe s3 ls \
  "s3://rl-ds-runs-$account-eu-north-1/drill/" --region eu-north-1
WSLENV=AWS_PROFILE AWS_PROFILE=rl-ds-operator .venv/Scripts/python.exe brief-16/tools/pull_results.py \
  drill/<drill_run_id>/result/ drill/<drill_run_id>/result/   # one prefix per folder
```

Check: `results/b19-live.ndjson` has one line per drill (at least 9), with
`results/b19-live.source.json` and `results/detail/live-detail-v1.ndjson`.

### 13. Tables and commit (session)

```bash
cd /mnt/c/pokusy/project52/brief-19
export PYTHONPATH=.
~/.venvs/project52/bin/python -m b19_score.live_table
~/.venvs/project52/bin/python -m b19_score.readme_blocks write
~/.venvs/project52/bin/python -m b19_score.claims_check
```

Check: the table says "k of 8" with no missing drill. Gate, commit and pull request as in step 7. The
switch stays `false`.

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

After an approved destroy (the plan says 0 to create, 0 to change, 11 to destroy):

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
