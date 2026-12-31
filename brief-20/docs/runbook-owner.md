# Brief 20: what is left for the owner

State on 2026-12-31: the plan is tagged (step 2), `20-sandbox` is deployed from commit `0369663` with the switch
`false` and tried (steps 3.1 to 3.6), the layer and the scripts are measured (step 5, without the replay record) and the agent
freeze is on `main` (6.1). The thirteen drills ran on Lambda (step 4): 11 as expected; drill 6 is a stated limit (ADR 0001).
The four resource drills, the smoke run and the contrast ran by 2026-12-31. The owner removed the stack on 2026-12-31
(step 8), so steps 3 to 6 are history.

A profile is set for one command only. Output that is kept or passed on must not hold the account ID, also inside
an ARN, a bucket name or an error message. `PLAN.md` wins over this file, the shared documents win over both.

## Where the commands run

Each block says **WSL** (your computer, from the repository root; reads only, profile `default`, and `git`/`gh`) or
**CloudShell** (AWS console, `eu-north-1`; the steps that need `rl-ds-operator`: the switch and the calls to the
analyst). From your computer `rl-ds-operator` cannot be used. A block without a label is WSL.

**What CloudShell does not protect.** The shell also holds the credentials of your console identity.
`AWS_PROFILE` only chooses which ones a command uses; it does not confine the cloned code or the installed packages
to that role. So check out the deployed commit, the one you reviewed, before anything is installed or run.

**The profile** `rl-ds-operator` is the one in your CloudShell (the Brief 16 session reported on 2026-12-29 that it
works there). If the first command below does not name `rl-ds-operator`, stop; never run a step without
`AWS_PROFILE`.

**Mask before you copy.** An AWS error can name the account ID. Replace every 12-digit number before you paste
CloudShell output anywhere.

**CloudShell setup**, once per session (`/tmp` is emptied when the session ends). Not tried yet:

First the profile and the code. `<deployed commit>` is the commit of the `terraform.yml` run that deployed the
stack (its page in GitHub):

```bash
AWS_PROFILE=rl-ds-operator aws sts get-caller-identity --query Arn --output text 2>&1 | sed -E 's/[0-9]{12}/<ACCT>/g'
git clone https://github.com/pdobesh/project52.git /tmp/project52
cd /tmp/project52
git checkout --detach <deployed commit>
git log -1 --oneline
```

**Stop** if the profile is not `rl-ds-operator`, the checkout fails or `git log` shows another commit. Only then
paste the second block:

```bash
cd /tmp/project52
sudo dnf install -y python3.12 </dev/null   # without this dnf swallows the rest of the paste
python3.12 -m venv /tmp/p52venv
/tmp/p52venv/bin/pip install --require-hashes --no-deps -r brief-20/requirements-dev.txt
/tmp/p52venv/bin/pip install --require-hashes --no-deps -r brief-16/requirements-live.txt
sw() { AWS_PROFILE=rl-ds-operator aws ssm put-parameter --region eu-north-1 \
  --name /rl/ds/agent/enabled --value "$1" --overwrite 2>&1 | sed -E 's/[0-9]{12}/<ACCT>/g'; }
```

`sw true` switches the agent on, `sw false` off; every step below that says so means this function. If the session ended while the switch
was `true`, switch off without any setup:

```bash
AWS_PROFILE=rl-ds-operator aws ssm put-parameter --region eu-north-1 \
  --name /rl/ds/agent/enabled --value false --overwrite
```

## Manual test 2 and room for the VPC

Question 19 is answered: you requested a quota of 6 VPCs in `eu-north-1` on 2026-12-25 and the read-only identity
reads 6. **Manual test 2** (Lambda in a VPC without routes) gave "go" on 2026-12-26: 4 of 4 attempts blocked (appendix of
`PLAN.md`).

Before deployment 1, check the room (read only; prints the quota and the number of VPCs):

```bash
cd /mnt/c/pokusy/project52
WSLENV=AWS_PROFILE AWS_PROFILE=default aws.exe service-quotas get-service-quota --region eu-north-1 \
  --service-code vpc --quota-code L-F678F1CE --query Quota.Value
WSLENV=AWS_PROFILE AWS_PROFILE=default aws.exe ec2 describe-vpcs --region eu-north-1 --query "length(Vpcs)"
```

## 0. Decisions and requests (no commands)

- [x] Accept or change `brief-20/docs/adr/0001-sandbox-boundary.md` (accepted on 2026-12-27).
- [ ] Approve the field `executor_contract_sha256` in `ds-interfaces-v1.md` (Brief 16 writes it), if not done.
- [x] Consent that `brief-20/handover/sandbox-drills.yml` becomes `.github/workflows/sandbox-drills.yml` (given on
  2026-12-26; in pull request 18).
- [x] The row for `sandbox-drills.yml`, job `live`, in `brief-16/docs/adr/0002-oidc-jobs.md` (on `main`).
- [x] `fetch-depth: 0` in the checkout of `.github/workflows/evals-live.yml` (on `main`).

## 1. Bootstrap

The first push is done. Every later change reaches `main` by a branch and a pull request, merged by rebase on
your word; a push still needs the security gate and the masking check (`CLAUDE.md`).

Bootstrap (only you; one for all briefs):

1. Wave 1 of the probe first: `brief-16/docs/runbook-probe.md`.
2. Apply `brief-16/bootstrap/` with the parts of `brief-20/bootstrap/`, the way Brief 16 describes it. Its
   commands are not repeated here. Read the summary of the plan and the cost estimate before you answer.
3. Check that the three roles of Brief 20 exist (read only; prints names):

```bash
cd /mnt/c/pokusy/project52
WSLENV=AWS_PROFILE AWS_PROFILE=default aws.exe iam list-roles --path-prefix /rl/ds/ \
  --query "Roles[?starts_with(RoleName, 'rl-ds-fn-') || RoleName=='rl-ds-ci-sandbox'].RoleName"
```

Then `16-base` through `terraform.yml` (step 3 shows how to watch and approve a run).

## 2. Tag `plan-b20-v1`

The tag must be older than the verifier measurement on `analysis-v1`, the drills and the first model call.
It is possible only when the plan has no `TO_FILL` field. On 2026-12-25 all fields are filled. A change of a
hashed file before the tag means filling its field again (`python3 tools/plan_hash.py code`).

```bash
cd /mnt/c/pokusy/project52/brief-20
PYTHONPATH=$HOME/.venvs/project52-site PYTHONDONTWRITEBYTECODE=1 python3 tools/plan_hash.py check
```

It must exit 0. Read `plan/analysis-plan-v1.yaml`, then tag the commit on `main` that holds it (after the merge:
a rebase changes the commit). The tag is annotated:

```bash
cd /mnt/c/pokusy/project52
git.exe fetch origin
git.exe log -1 --oneline origin/main -- brief-20/plan/analysis-plan-v1.yaml
git.exe tag -a plan-b20-v1 -m "Analysis plan of Brief 20, version 1" <commit>
git.exe push origin plan-b20-v1
```

A later change is a new plan version and a row in `plan/deviations.md`.

## 3. Deploy `20-sandbox` (manual test 2: go)

**History since 2026-12-31:** `20-sandbox` is retired in `brief-16/ops/stack.sh`. No ordinary run of `terraform.yml` offers
or updates it any more, so the steps of this section, 3.7 included, no longer work as written. A new deployment needs a
pull request that takes the stack out of `RETIRED`.

**What deployment 1 needs:** the room for one more VPC (check above), the bootstrap (step 1), `16-base` applied
and the profile `rl-ds-operator` in CloudShell (see "Where the commands run").
The frozen set is already on `main`. The stack folder is on `main` too, so
**every run of `terraform.yml` after `16-base` offers to apply it**; reject until these conditions hold.

**Cost** (estimates; unit prices not checked against the price list):

|What|USD|
|---|---|
|Stack with no calls, per month|about 0.01: two zips in S3 (about 86 MB for each build that was applied) and logs. VPC, subnet, security group, idle functions and a standard parameter have no hourly price|
|Steps 3.4 to 3.6, once|below 0.01|
|All sandbox runs of the brief (7,560 of them, 2.5 GB billed)|1.6 at 5 s each, 3.2 at 10 s, 9.4 at 30 s. Plan about 5, cap 7|

Do the steps one at a time. If a stop condition holds, do not go on; tell the session what you saw.

### 3.1 Start the run

```bash
cd /mnt/c/pokusy/project52
gh.exe workflow run terraform.yml --ref main
gh.exe run list --workflow terraform.yml --limit 3
gh.exe run view <run id> --web
```

Expected: the job `build` is green (about 5 minutes for the two zips of this brief, built twice) and prints one
SHA-256 for `analyst` and one for `sandbox`. **Write both down.** Then `plan-20-sandbox` runs; it may first wait
until you have approved or rejected the earlier stacks, one at a time.
**Stop** when `build` fails (no stack of any brief can be planned then) or `plan-20-sandbox` fails.

### 3.2 Read the plan of `plan-20-sandbox`

Expected: **8 to add, 0 to change, 0 to destroy**: `aws_vpc`, `aws_subnet`, `aws_security_group`, two
`aws_cloudwatch_log_group`, two `aws_lambda_function` (`rl-ds-sandbox`, `rl-ds-analyst`) and
`aws_ssm_parameter` with the value `false`.
**Stop** (reject) on any change or destroy, on an internet or NAT gateway, endpoint, route, security group rule,
IAM resource, function URL or permission, when `rl-ds-sandbox` has no `vpc_config` or has environment variables,
or when an account ID is visible in the log. If one is visible, delete the logs of that run on its page in GitHub
(the log is public) before anything else.

### 3.3 Approve `ds` for `apply-20-sandbox` only

Expected: the job is green; it uploads the two zips to `packages/20-sandbox/` and applies the saved plan.
**Stop** when it fails. Do not clean up by hand: what was created stays in the state and the next run goes on.
`VpcLimitExceeded` means no room for the VPC. To give up, destroy the stack (step 8).

### 3.4 Check what stands (read only)

```bash
cd /mnt/c/pokusy/project52
ro() { WSLENV=AWS_PROFILE AWS_PROFILE=default aws.exe --region eu-north-1 --output text "$@" | tr -d '\r'; }
ro lambda get-function-configuration --function-name rl-ds-sandbox \
  --query "[State, MemorySize, Timeout, length(VpcConfig.SubnetIds)]"
ro lambda get-function-configuration --function-name rl-ds-analyst --query "[State, MemorySize, Timeout]"
ro ec2 describe-security-groups --filters Name=tag:ManagedBy,Values=20-sandbox \
  --query "SecurityGroups[].[length(IpPermissions), length(IpPermissionsEgress)]"
vpc=$(ro ec2 describe-vpcs --filters Name=tag:ManagedBy,Values=20-sandbox --query "Vpcs[0].VpcId")
ro ec2 describe-route-tables --filters "Name=vpc-id,Values=$vpc" --query "RouteTables[].Routes[].GatewayId"
ro ssm get-parameter --name /rl/ds/agent/enabled --query Parameter.Value
```

Expected, line by line: `Active 2048 60 1`; `Active 512 90`; `0 0`; `local`; `false`.
**Stop** on anything else and leave the switch `false`.

### 3.5 The call with the switch off is refused

**CloudShell**, after the setup. Run the demo from the commit that was deployed; another executor contract is
refused. The question is the first of `analysis-v1`.

```bash
cd /tmp/project52/brief-20
demo() { PYTHONPATH=.:tools:../brief-16 PYTHONDONTWRITEBYTECODE=1 AWS_PROFILE=rl-ds-operator \
  /tmp/p52venv/bin/python -m b20_exec.run --backend lambda --question 0374c2245620c4c2 --script reference "$@" </dev/null
  echo "exit=$?"; }
demo
```

Expected: `refused: switch_off` and `exit=3`.
**Stop** on any other output; `exit=4` means a missing profile, role or function.

### 3.6 One real call, then switch off again

First the same question on `local` (no AWS):

```bash
cd /mnt/c/pokusy/project52/brief-20
PYTHONPATH=$HOME/.venvs/project52-site:.:tools:../brief-16 PYTHONDONTWRITEBYTECODE=1 OMP_NUM_THREADS=1 \
  python3 -m b20_exec.run --backend local --question 0374c2245620c4c2 --script reference
```

Expected: `exit_status: ok` and a line `result_vars_sha256: <hash>`. A `timeout` here means a busy machine: run it
again when nothing else runs. Then in **CloudShell**, with that hash (`sw` from the setup, `demo` from step 3.5):

```bash
cd /tmp/project52/brief-20
sw true
sleep 15
demo --expect <hash> --repeat 5 --timing results/detail/demo-timing-lambda.json
sw false
```

Expected: `exit_status: ok`, `exit=0` and the same hash as on `local`. **Run `sw false` also after a failure.**
**Stop** on `exit=1` (the program did not end `ok`), `4` (AWS), `5` (manifest) or `6` (the backends differ). The
timing file holds the run times; download it (CloudShell: Actions, Download file,
`/tmp/project52/brief-20/results/detail/demo-timing-lambda.json`) and put it into the same folder of your
computer. A median `duration_ms` above 15,000 needs your decision before the live run
(Lambda alone would cost about 4.7 USD of the cap of 7).

### 3.7 Deployment 2, after the tag

The zips of deployment 1 already hold the whole analyst, the `dev` set included (the `dev_fresh` sets are for
`local` only and are not packed). So deployment 2 changes something only when the code, contracts or sets of the
package changed after deployment 1. Start a run as in 3.1 with the switch `false` and no drill or queue running.

- `plan-20-sandbox` shows no changes: there is no deployment 2. Note that in `DECISIONS.md`.
- It changes **only** `rl-ds-analyst` (1 to change): approve, then repeat 3.4 to 3.6 and run the checks below.
  The demo of 3.6 has to give the same hash as after deployment 1.
- **Stop** (reject) when it changes `rl-ds-sandbox` or anything else. The `sandbox` hash then differs from the one
  of deployment 1: a changed source, or a new runner image with another `strip` or `zlib`. Applying it needs a
  row in `DECISIONS.md` and a new demo.

Every further deployment is a deviation in `DECISIONS.md`.

**Checks of deployment 2:** one `dev` set, one relation, `replay` and a refused contract. (With the switch off the
call is step 3.5.) First the hashes on `local` (no AWS):

```bash
cd /mnt/c/pokusy/project52/brief-20
loc() { PYTHONPATH=$HOME/.venvs/project52-site:.:tools:../brief-16 PYTHONDONTWRITEBYTECODE=1 OMP_NUM_THREADS=1 \
  python3 -m b20_exec.run --backend local --question 0374c2245620c4c2 --script reference "$@"; echo "exit=$?"; }
loc --set fixtures/labsim/v1/analysis-dev-v1 --question 02cc3ab4908f9f11
loc --relation dup_rows
loc --relation replay
```

Expected three times: `exit_status: ok`, `exit=0` and a line `result_vars_sha256: <hash>`; the last run also
`replay_ok: true`. Then the same on Lambda in **CloudShell**, with these three hashes (`sw` from the setup, `demo`
from step 3.5):

```bash
cd /tmp/project52/brief-20
sw true
sleep 15
demo --set fixtures/labsim/v1/analysis-dev-v1 --question 02cc3ab4908f9f11 --expect <hash of the dev set>
demo --relation dup_rows --expect <hash of the relation>
demo --relation replay --expect <hash of the replay>
demo --invalid-contract
sw false
```

Expected: three times `exit=0` with the hash of `local`; `relation_info` with `"applicable": true` for the
relation; `replay_ok: true`; for the last call `refused: contract_invalid` and `exit=3`. **Run `sw false` also
after a failure.** **Stop** on anything else: `exit=6` means other numbers, a replay that differs, or an invalid
contract that was not refused.

## 4. Drills

The analyst refuses every request while the switch is not `true`, also without a model.

Resource drills 7 to 10 on a disposable runner (never on your machine):

```bash
cd /mnt/c/pokusy/project52
gh.exe workflow run ci.yml --ref main -f heavy_brief=20
gh.exe run list --workflow ci.yml --limit 3
```

`ci/heavy.sh` fetches the tag itself; without the tag the lines get `plan_sha256` null and table 3 leaves them
out, so push the tag first. Keep the lines (the tool wrote them; do not edit the file):

```bash
cd /mnt/c/pokusy/project52
set -o noclobber   # an existing result file is never overwritten
gh.exe run view <run id> --log | tr -d '\r' | grep '"schema":"drill-result/v1"' | sed 's/^[^{]*//' \
  > brief-20/results/detail/drills-local-heavy.ndjson
set +o noclobber
```

Then the thirteen drills (only after the workflow is in `.github/workflows/`). First `sw true` in **CloudShell**,
then in **WSL**:

```bash
cd /mnt/c/pokusy/project52
gh.exe workflow run sandbox-drills.yml --ref main
gh.exe run list --workflow sandbox-drills.yml --limit 3
```

After the run, `sw false` in **CloudShell** unless the live run follows at once. Then take the two files in **WSL**
(it only reads the runs bucket). The run ID (`b20-…`) is in the last line of the step "keep the lines":

```bash
cd /mnt/c/pokusy/project52
WSLENV=AWS_PROFILE AWS_PROFILE=default .venv/Scripts/python.exe brief-16/tools/pull_results.py \
  sandbox-drills/<run_id>/
```

A drill that differs from the plan stays in the table. A `blocked` without a working control is
`inconclusive`. Run again rather than edit.

## 5. Layer on the scripts (no AWS; the session can run it for you)

After the tag, on a clean `brief-20/`. The first two commands each refuse a tree with uncommitted changes, so the
result files of `layer` are committed (by explicit path, through the security gate) before `scripts` starts:

```bash
cd /mnt/c/pokusy/project52/brief-20
export PYTHONPATH=$HOME/.venvs/project52-site:.:tools:../brief-16 PYTHONDONTWRITEBYTECODE=1 OMP_NUM_THREADS=1
set_dir=fixtures/labsim/v1/analysis-v1
python3 tools/run_verifier.py layer --set "$set_dir" --fresh fixtures/fresh-v1 --mutants results/detail/mutants-analysis-v1.ndjson
# commit results/b20-verifier.ndjson and results/detail/b20-verifier-detail.ndjson, then:
python3 tools/run_verifier.py scripts --set "$set_dir" --fresh fixtures/fresh-v1
python3 tools/replay.py record --set "$set_dir" --mutants results/detail/mutants-analysis-v1.ndjson
```

## 6. Live run

Before it: the tag is older than the freeze of the agent; the drills finished; deployment 2 done; the gate passed;
`fetch-depth: 0` is in `evals-live.yml`; no queue of `project52` or `project51` is running; briefs 16, 17 and 18 are
not waiting.

**6.1 Freeze the agent** (no AWS; the session can run it for you). The two hashes are those of the entry
`20-sandbox` in the job `build` of the deployment that stands:

```bash
cd /mnt/c/pokusy/project52/brief-20
python3 tools/freeze_agent.py write --sandbox-package-sha256 <hex> --analyst-package-sha256 <hex>
```

It writes `evals/agent-freeze-v1.json`. Commit it through the gate and merge it. Just before each live start, check
that it still matches what is deployed (the live run itself compares only the sandbox package):

```bash
cd /mnt/c/pokusy/project52/brief-20
python3 tools/freeze_agent.py check --sandbox-package-sha256 <hex> --analyst-package-sha256 <hex>
```

**6.2 Smoke, then contrast.** First `sw true` in **CloudShell**, then in **WSL**:

```bash
cd /mnt/c/pokusy/project52
gh.exe workflow run evals-live.yml --ref main -f brief=20 -f suite=agent-smoke
gh.exe run list --workflow evals-live.yml --limit 3
```

Only when the smoke run meets the criteria of `PLAN.md`:

```bash
gh.exe workflow run evals-live.yml --ref main -f brief=20 -f suite=agent-contrast
```

After exit code 75, and only then, go on with the same run:

```bash
gh.exe workflow run evals-live.yml --ref main -f brief=20 -f suite=agent-contrast -f resume_run_id=<run_id>
```

**6.3 Switch off and take the rows** (at most 3,600 calls for Brief 20 in `rl-ds-budget`). `sw false` in
**CloudShell**, then in **WSL** (reads only):

```bash
cd /mnt/c/pokusy/project52
WSLENV=AWS_PROFILE AWS_PROFILE=default .venv/Scripts/python.exe brief-16/tools/pull_results.py \
  runs/brief-20/<run_id>/
```

**6.4 Take the detail records** of the same run (they are not result lines, so `pull_results.py` leaves them).
**WSL**, reads only; that the profile `default` may read these objects is not tried. On `AccessDenied` stop and
tell the session.

```bash
cd /mnt/c/pokusy/project52
run=<run_id>
acc=$(WSLENV=AWS_PROFILE AWS_PROFILE=default aws.exe sts get-caller-identity --query Account --output text | tr -d '\r')
WSLENV=AWS_PROFILE AWS_PROFILE=default aws.exe s3 cp --recursive --only-show-errors \
  "s3://rl-ds-runs-$acc-eu-north-1/runs/brief-20/$run/side/" ".scratch/b20-side/$run" 2>&1 | python3 tools/mask.py
unset acc
python3 brief-20/tools/agent_detail.py --side ".scratch/b20-side/$run" --suite agent-contrast
```

For the smoke run repeat 6.3 and 6.4 with its run ID and `--suite agent-smoke`.

**6.5 Check the manifests** (acceptance check 8). Copy `exec/` of the runs bucket into `.scratch/` (it holds code
written by the model: do not run it and do not commit it), then check:

```bash
cd /mnt/c/pokusy/project52
acc=$(WSLENV=AWS_PROFILE AWS_PROFILE=default aws.exe sts get-caller-identity --query Account --output text | tr -d '\r')
WSLENV=AWS_PROFILE AWS_PROFILE=default aws.exe s3 cp --recursive --only-show-errors \
  "s3://rl-ds-runs-$acc-eu-north-1/exec/" .scratch/b20-exec 2>&1 | python3 tools/mask.py
unset acc
cd brief-20
python3 tools/check_ac8.py --run-id <run_id> --exec ../.scratch/b20-exec --records ../.scratch/b20-side/<run_id>
```

Exit 0 is met, 1 not met, 3 nothing to check.

## 7. Tables and evidence

```bash
cd /mnt/c/pokusy/project52/brief-20
export PYTHONPATH=$HOME/.venvs/project52-site:.:tools:../brief-16 PYTHONDONTWRITEBYTECODE=1
python3 tools/make_tables.py --write   # needs README.md with its markers
python3 tools/make_tables.py --check
```

The session writes the README, `DECISIONS.md`, `TALK.md` and `validation/claims.yaml` from these files. Results
are committed through the security gate.

## 8. Teardown

Order: evidence in Git, switch `false`, destroy `20-sandbox`, leftovers. The bootstrap comes last
(`brief-16/ops/README.md`), because Lambda needs its role while it deletes network interfaces.

`teardown.sh before` needs the drill, heavy, smoke and contrast result files committed. For a group that was never
run, and only then, add `--without drills`, `--without heavy`, `--without smoke` or `--without contrast`.

```bash
cd /mnt/c/pokusy/project52
WSLENV=AWS_PROFILE AWS_PROFILE=default bash brief-20/tools/teardown.sh before
gh.exe workflow run terraform.yml --ref main -f destroy_stack=20-sandbox
gh.exe run list --workflow terraform.yml --limit 3
```

Read the masked destroy plan (0 to add, 0 to change) before you approve `ds`. It cannot be undone. Up to 20
minutes later:

```bash
cd /mnt/c/pokusy/project52
WSLENV=AWS_PROFILE AWS_PROFILE=default bash brief-20/tools/teardown.sh after
```

The stack is retired in `brief-16/ops/stack.sh`, so no later run on `main` creates it again; its folder stays in Git. Keep the masked list as
`brief-20/results/detail/leftovers.txt`, also when it is empty. Object versions are deleted only by you, with
the teardown of `16-base`.
