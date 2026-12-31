# Owner runbook: the remaining steps of Brief 17

Only the owner runs the AWS and GitHub steps. Commands are WSL bash and start at the root of the main
checkout (`cd /mnt/c/pokusy/project52`, branch `main`), not of a worktree. This runbook starts after
`brief-17` was merged into `main`. Never paste an account ID into a file of the repository; mask output
with `python3 brief-17/tools/mask_evidence.py`.

After every merge on GitHub, update the checkout: `git.exe pull --ff-only origin main`. Once the ruleset
exists, a file made here (results, hand-overs, locks) reaches `main` only on a branch and by pull
request, after the security gate. Every push to `main` also starts `terraform.yml`; approve an apply only
when its section says so.

Prepare once. The Windows environment `.venv` is for tools that call AWS
(`brief-16/docs/runbook-probe.md`, "Prepare once"). The WSL environment `$PY` is for tools that write
hashed files:

```bash
cd /mnt/c/pokusy/project52
py.exe -3.12 -m venv .venv
.venv/Scripts/python.exe -m pip install --require-hashes --no-deps -r brief-16/requirements-live.txt
python3.12 -m venv ~/.venvs/b17
for f in requirements requirements-jobs requirements-serve; do
  ~/.venvs/b17/bin/python -m pip install --require-hashes --no-deps -r "brief-17/$f.txt"
done
```

Set in every new shell (plain variables, not exported; the value is never printed). `ACCT` works only
after step 6 of section 1:

```bash
cd /mnt/c/pokusy/project52
PY=~/.venvs/b17/bin/python
ACCT=$(WSLENV=AWS_PROFILE AWS_PROFILE=rl-ds-operator aws.exe sts get-caller-identity \
  --query Account --output text | tr -d '\r')
```

## Where the operator steps run

From the owner's computer `rl-ds-operator` cannot be used, so every command with that profile runs in
**CloudShell** (AWS console, `eu-north-1`), where the profile exists since 2026-12-29. There the command has
no `WSLENV`, `aws` instead of `aws.exe`, and `/tmp/p52venv/bin/python` instead of `.venv/Scripts/python.exe`.
A command without `AWS_PROFILE` runs there as the console identity, which stands in for `tf-admin`. Plain
reads (downloads of sections 5, 7 and 9, `get-item`) can also be done by the agent session as `claude-ro`.

Setup, once per CloudShell session (`/tmp` is emptied when the session ends). `<commit>` is a
commit of `main` that you reviewed; stop if the first command does not name `rl-ds-operator`:

```bash
AWS_PROFILE=rl-ds-operator aws sts get-caller-identity --query Arn --output text 2>&1 | sed -E 's/[0-9]{12}/<ACCT>/g'
git clone -q https://github.com/pdobesh/project52.git /tmp/project52
cd /tmp/project52 && git checkout -q --detach <commit> && git log -1 --oneline
sudo dnf install -y -q python3.12 < /dev/null && python3.12 -m venv /tmp/p52venv
/tmp/p52venv/bin/pip install -q --require-hashes --no-deps -r brief-16/requirements-live.txt < /dev/null
ACCT=$(AWS_PROFILE=rl-ds-operator aws sts get-caller-identity --query Account --output text)
echo "account digits: ${#ACCT}"
```

The last line must print 12. Without `< /dev/null`, `dnf` reads the pasted lines after it as its own input and
they never run; this happened on 2026-12-30.

An evidence file leaves CloudShell with **Actions, Download file**, never by copying its text. Compare the
SHA-256 printed there with the one of the file in the repository.

## 0. Before anything

1. No plan question is open: 9, 12, 13, 14 and 15 and ADR `docs/adr/0001-release-path.md` are approved.
   The plan itself (rules, thresholds, drill sets) is approved in section 2.
2. `model-release.yml` is on `main` with the merge. Do step 1 of section 1 before any start of that
   workflow.

## 1. Permissions and probe

The order is that of `brief-16/docs/runbook-first-push.md`. Skip what is already done there.

1. Environments (`ds`, `ds-release`, `ds-holdout`: you as required reviewer, `main` only, no admin
   bypass, "Prevent self-review" off), repository settings and the secret `ACCOUNT_ID`: its sections 2
   to 4, with the check command of section 2. An environment that a workflow names but that does not
   exist is created **without** a reviewer. CI and the token claims: its section 5.
2. Probe wave 1 (reads only), before the bootstrap. A result of 2026-12-26 is in
   `brief-16/handover/probe/`; run it again only if you need to:

   ```bash
   WSLENV=AWS_PROFILE AWS_PROFILE=tf-admin .venv/Scripts/python.exe brief-16/tools/probe_ds.py --wave 1 --run
   ```

3. Bootstrap, with the parts of all briefs (`brief-17/bootstrap/` is on `main` now): its section 7.
   First `tools/apply.py bootstrap --profile tf-admin --plan-only`; after you compared the token claims,
   `trust_confirmed: true` in `brief-16/bootstrap/roles.yaml`, committed and pushed; then the apply.
4. Ruleset: its section 8.
5. Stack `16-base`: its section 9, `gh.exe workflow run terraform.yml --ref main`. Approve `ds` for
   `apply-16-base` only. The same run then asks for `apply-17-serve`: **reject it** (section 3 deploys it).
6. Add the profile `rl-ds-operator` to `~/.aws/config`: its section 10.
7. Probe wave 2, which creates and deletes test resources. `17-serve` needs tests 1, 3, 4 and 5:

   ```bash
   WSLENV=AWS_PROFILE AWS_PROFILE=rl-ds-operator .venv/Scripts/python.exe brief-16/tools/probe_ds.py \
     --wave 2 --run --allow-writes --allow-costs
   ```

   Test 7 (token claims and attestation) is the first `demo` run of section 4 below.

## 2. Pin the frozen sets and tag the plan

A session can prepare the files; you review and tag.

Before you start, `triage-v1` must have its `holdout` split. Follow `brief-16/labsim/README.md`,
"Holdout: runbook for the owner", in an own clone outside any session; its pull request changes
`tasks.holdout.ndjson`, `manifest.json` and `SHA256SUMS` and must be on `main`. The labels stay with you
until Brief 18 has the holdout bucket. The split changes `taskset_sha256` of `triage-v1`, so pin only
afterwards. Without the split the release job refuses to start.

1. In the branch that will carry the pins, merge `main` first, so that the holdout files are present.
2. Add `triage-v1` and `triage-llm-v1` (path `../brief-16/fixtures/labsim/v1/<id>`, `taskset_sha256`
   from the manifest) to `brief-17/config/tasksets.lock.json`, and the same hashes to the plan.
3. Draw the golden list (reads task lines only), in the checkout of that branch (change the `cd` path
   if that is a worktree):

   ```bash
   cd /mnt/c/pokusy/project52/brief-17
   mkdir -p handover
   $PY -m b17_release.golden ../brief-16/fixtures/labsim/v1/triage-v1 --out handover/golden-ids-v1.txt
   sha256sum handover/golden-ids-v1.txt   # goes into golden.sha256 of the plan
   $PY plan/planfile.py check             # must print "complete"
   cd ..
   ```

4. Review the rules and the plan, set its `status` and `approval` fields, merge to `main`, then:

   ```bash
   git.exe fetch origin
   git.exe pull --ff-only origin main
   git.exe tag -a plan-b17-v1 -m "Brief 17 release plan v1" origin/main
   git.exe push origin plan-b17-v1
   mkdir -p brief-17/results/detail
   git.exe show -s --format='plan-b17-v1 %H %cI' 'plan-b17-v1^{commit}' | tr -d '\r' \
     > brief-17/results/detail/b17-plan-tag.txt
   ```

   A later change of the plan is a new version, a new tag and a row in `plan/deviations.md`.

## 3. Deploy the stack `17-serve`

Needs sections 1 and 2 done. The stack folder is on `main` already, so start the workflow:

```bash
gh.exe workflow run terraform.yml --ref main
```

Read the masked plan in the log of `plan-17-serve` and the cost estimate (about 0.6 USD for the whole
brief, live calls included), then approve `ds` for `apply-17-serve` only. When the apply has finished,
turn the switch on (the first apply leaves it `false`):

```bash
WSLENV=AWS_PROFILE AWS_PROFILE=rl-ds-operator aws.exe ssm put-parameter --region eu-north-1 \
  --name /rl/ds/model/enabled --type String --value true --overwrite
```

## 4. Skeleton demo

```bash
gh.exe workflow run model-release.yml --ref main -f mode=demo
```

Read the `train` job (claims of the token, attestation: probe test 7), then approve `ds-release`.
Expected: both jobs pass; the job `release` prints `"answered":10`, `"errors":0`, and the alias is back on
version 1. Keep the masked job output with the model evidence ID, the version number and the
inference-log keys (the job output masks them as `<id>`; the full keys are in
`release-log/<run_id>/release.json`). The demo refuses to run once a real release is live.

## 5. Live calls (evals-live.yml)

Needs the tag of section 2, the pinned sets on `main` and `16-base`. One run at a time, never beside the
queue of `project51`. The winning prompt and every prompt file must be on `main` before the run. Start the
next suite only when the run before it has ended; `prompt-dev-00` is a smoke run of 3 tasks.

```bash
gh.exe workflow run evals-live.yml --ref main -f brief=17 -f suite=prompt-dev-00
gh.exe workflow run evals-live.yml --ref main -f brief=17 -f suite=prompt-dev-01
```

After exit code 75 start the same suite again with `-f resume_run_id=<run_id>`, where `<run_id>` is the
`b17-...` ID that the job printed, not the number of the GitHub run. Download each finished run:

```bash
WSLENV=AWS_PROFILE AWS_PROFILE=rl-ds-operator .venv/Scripts/python.exe \
  brief-16/tools/pull_results.py runs/brief-17/<run_id>/
```

Select the prompt from all iterations so far. `tuning_finished` must be true (two iterations without
improvement, or ten); otherwise run the next `prompt-dev-NN`. `prompt-01` to `prompt-03` exist; a later
one is a new `evals/prompts/prompt-NN.txt` that must be merged first. With `prompt-01` alone the tuning
is never finished.

```bash
cd /mnt/c/pokusy/project52/brief-17
$PY -m evals.select_prompt results/b17-prompt-dev-[0-9][0-9].ndjson   # the smoke suite 00 is ignored
cd ..
```

Merge `evals/prompt-lock.json` to `main`. The scoreboard also waits for the tag `plan-b18-v1` of Brief 18
on GitHub. Sections 6 to 9 do not wait for the scoreboard.

```bash
gh.exe workflow run evals-live.yml --ref main -f brief=17 -f suite=scoreboard
```

Then pull it as above, and save the call count:

```bash
WSLENV=AWS_PROFILE AWS_PROFILE=rl-ds-operator aws.exe dynamodb get-item --region eu-north-1 \
  --table-name rl-ds-budget --key '{"budget_id":{"S":"brief-17"}}' --output json \
  | tr -d '\r' | python3 brief-17/tools/mask_evidence.py > brief-17/results/detail/b17-budget.json
```

## 6. First release

Needs the tag, the pinned sets, `handover/golden-ids-v1.txt` on `main`, `17-serve` and the switch on.

```bash
gh.exe workflow run model-release.yml --ref main -f mode=release
```

Read p0 next to the rules share in the `train` summary, then approve `ds-release`. Expected: the job
passes with `"outcome":"promoted"` (any other outcome except `already_live` fails the job). Note the
`run_id` (`b17-...`) from its output. Tell Brief 18 that no other model will be released until it has
scored the holdout.

## 7. Download the release log and hand over

`pull_results.py` takes only result lines, so copy the folder, to a place outside the repository:

```bash
RUN=<run_id of the release>
WSLENV=AWS_PROFILE AWS_PROFILE=rl-ds-operator aws.exe s3 cp --recursive \
  "s3://rl-ds-runs-$ACCT-eu-north-1/release-log/$RUN/" "../b17-release-log/$RUN/"
cp "../b17-release-log/$RUN/predictions-v1.jsonl" brief-17/handover/predictions-v1.ndjson
cp "../b17-release-log/$RUN/inference-log.jsonl" brief-17/handover/inference-log-sample-v1.ndjson
python3 brief-17/tools/write_drill_results.py --release "../b17-release-log/$RUN"
mkdir -p brief-17/results/detail
for f in manifest attestation-verify; do
  python3 brief-17/tools/mask_evidence.py < "../b17-release-log/$RUN/$f.json" \
    > "brief-17/results/detail/b17-$f.json"
done
```

Add the `llm` rows of the scoreboard run now, before the first commit of the handover file. Brief 18 pins
the SHA-256 of the whole file, so it never changes after that commit: if the run of section 5 is not
pulled yet, pull it first, or commit the file without `llm` rows for good. The tool reads
`results/detail/b17-scoreboard.predictions.ndjson` and needs `evals/prompt-lock.json`; it refuses an
incomplete or foreign file and then leaves the handover file as it was.

```bash
python3 brief-17/tools/append_llm_predictions.py
```

The evidence ID is the field `evidence` of `results/detail/b17-release.json`. Run the security gate,
commit and merge `results/` and `handover/`: the drill reads `results/detail/b17-release.json` and
`handover/predictions-v1.ndjson` from `main`.

A release that was started again logs `"outcome":"already_live"` and no `inference-log.jsonl`. Then take
`release.json` and `inference-log.jsonl` from the folder of the first run, and `predictions-v1.jsonl` and
`oof.jsonl` from the second.

## 8. Refusals and switch drill

The bucket policy lets only `rl-ds-ci-train` write `models/`, so the write-once refusal is taken under
`probe/`, which only the operator writes; the `update-item` needs `tf-admin`. The first upload there
succeeds, the second must be refused with `PreconditionFailed`. The `update-item` must be refused
with `ConditionalCheckFailedException`. `AccessDenied` shows neither and does not count.

Both parts run in CloudShell after the setup above:

```bash
cd /tmp/project52
BUCKET="rl-ds-registry-$ACCT-eu-north-1"
KEY="probe/b17-write-once-$(date -u +%Y%m%dT%H%M%SZ)"
{
  AWS_PROFILE=rl-ds-operator aws s3api put-object --region eu-north-1 \
    --bucket "$BUCKET" --key "$KEY" --if-none-match '*' > /dev/null &&
  AWS_PROFILE=rl-ds-operator aws s3api put-object --region eu-north-1 \
    --bucket "$BUCKET" --key "$KEY" --if-none-match '*'
  aws dynamodb update-item --region eu-north-1 \
    --table-name rl-ds-registry --key '{"model_id":{"S":"triage-clf"},"item_id":{"S":"alias#live"}}' \
    --update-expression 'SET updated_at = updated_at' --condition-expression '#r = :r' \
    --expression-attribute-names '{"#r":"revision"}' \
    --expression-attribute-values '{":r":{"N":"-1"}}'
} 2>&1 | /tmp/p52venv/bin/python brief-17/tools/mask_evidence.py > ~/b17-conditional.txt
cat ~/b17-conditional.txt; sha256sum ~/b17-conditional.txt
```

Switch drill, after the release. It turns the switch off and on again and must show at most 10 seconds
(`"passed": true`, exit code 0). It does not overwrite an earlier result:

```bash
cd /tmp/project52
AWS_PROFILE=rl-ds-operator /tmp/p52venv/bin/python brief-17/tools/switch_drill.py \
  brief-16/fixtures/labsim/v1/triage-v1/tasks.ndjson --out ~/b17-switch.json; echo "exit=$?"
sha256sum ~/b17-switch.json
aws ssm get-parameter --region eu-north-1 --name /rl/ds/model/enabled --query Parameter.Value --output text
```

The last line must print `true`; it runs as the console identity, because `rl-ds-operator` may write the
switch but not read it. Download both files to `brief-17/results/detail/`.

## 9. Rollback drill

Done on 2026-12-30 in 2 h 33 min, with one approval after the first quarter of an hour. To repeat it:

```bash
gh.exe workflow run model-release.yml --ref main -f mode=drill
```

Resuming is switched off: the job refuses `drill_set` and `resume_from`, because `resume_from` is not
checked against the stored results. After a stop, start a new drill. The stopped one stays in
`release-log/`. Download it too and record it, so that the README names it:
`python3 brief-17/tools/write_drill_results.py --stopped ../b17-release-log/<run_id>`.
A stopped drill is downloaded with the same command as the finished one. The run ID is printed by the
job as `drill_set: b17-...`. The two AWS commands only read. On 2026-12-30 the agent session ran the same reads
as `claude-ro` after the owner agreed to the download; in CloudShell use the form of "Where the operator steps
run":

```bash
DRILL=<run_id of the finished drill>
WSLENV=AWS_PROFILE AWS_PROFILE=rl-ds-operator aws.exe s3 cp --recursive \
  "s3://rl-ds-runs-$ACCT-eu-north-1/release-log/$DRILL/" "../b17-release-log/$DRILL/"
python3 brief-17/tools/write_drill_results.py "../b17-release-log/$DRILL"
WSLENV=AWS_PROFILE AWS_PROFILE=rl-ds-operator aws.exe dynamodb get-item --region eu-north-1 \
  --table-name rl-ds-registry --key '{"model_id":{"S":"triage-clf"},"item_id":{"S":"alias#live"}}' \
  --output json | tr -d '\r' | python3 brief-17/tools/mask_evidence.py \
  > brief-17/results/detail/b17-alias-after-drill.json
```

The last file must name the artefact of `handover/predictions-v1.ndjson` in state `live`. Commit and merge
`results/`. Then tell Brief 18 that the drill has ended.

## 10. Offline scoreboard, cost and README

Download the released `model.onnx` outside the repository; `score_offline.py` refuses another hash than
the released one. `oof.jsonl` and the release log come from section 7. Without a scoreboard run leave out
`--llm`; the README then shows no LLM rows. Both tools check the tag `plan-b17-v1`, so in WSL they need a
clone made there: Git in WSL cannot follow a worktree made by Git for Windows.

```bash
RUN=<run_id of the release>
SHA=$(python3 -c 'import json; print(json.load(open("brief-17/results/detail/b17-release.json"))["artefact_sha256"])')
WSLENV=AWS_PROFILE AWS_PROFILE=rl-ds-operator aws.exe s3 cp \
  "s3://rl-ds-registry-$ACCT-eu-north-1/models/triage-clf/$SHA/model.onnx" ../b17-release-log/model.onnx
cd /mnt/c/pokusy/project52/brief-17
$PY tools/score_offline.py --model ../../b17-release-log/model.onnx \
  --oof "../../b17-release-log/$RUN/oof.jsonl" --llm results/b17-scoreboard.ndjson
$PY tools/leakage.py
cd ..
```

`cost.py` needs measured numbers, taken before the destroy: the mean billed duration from the `REPORT`
lines of `/aws/lambda/rl-ds-model` (`<ms>`; `rl-ds-operator` may not read these lines, `claude-ro` may),
only for the time of the release run, because the drill has versions that wait on purpose; stored bytes of the bucket prefixes (`<n>`, first number), bytes of the log groups (second
number), and the storage and log prices of `eu-north-1` from the price pages. `storedBytes` of a log group
lags behind; after a busy day take the sum of the metric `IncomingBytes` (`AWS/Logs`) instead.

```bash
WSLENV=AWS_PROFILE AWS_PROFILE=tf-admin aws.exe logs filter-log-events --region eu-north-1 \
  --log-group-name /aws/lambda/rl-ds-model --filter-pattern REPORT --query 'events[].message' \
  --output json | python3 -c 'import json,re,sys
v=[int(re.search(r"Billed Duration: (\d+)", m)[1]) for m in json.load(sys.stdin)]
print(sum(v)/len(v), "ms, mean of", len(v))'
for p in registry/snapshots/ registry/models/ registry/releases/ registry/packages/17-serve/ \
         runs/inference-log/ runs/labels/ runs/release-log/; do
  WSLENV=AWS_PROFILE AWS_PROFILE=rl-ds-operator aws.exe s3api list-objects-v2 --region eu-north-1 \
    --bucket "rl-ds-${p%%/*}-$ACCT-eu-north-1" --prefix "${p#*/}" --query 'Contents[].Size' --output json
done | python3 -c 'import json,sys
d=json.JSONDecoder(); s=sys.stdin.read().strip(); total=0
while s:
    v,i=d.raw_decode(s); total+=sum(v or []); s=s[i:].strip()
print(total, "stored bytes")'
WSLENV=AWS_PROFILE AWS_PROFILE=rl-ds-operator aws.exe logs describe-log-groups --region eu-north-1 \
  --log-group-name-prefix /aws/lambda/rl-ds-model --query 'sum(logGroups[].storedBytes)' --output json
```

```bash
cd /mnt/c/pokusy/project52/brief-17
$PY tools/cost.py --release-log "../../b17-release-log/$RUN" --billed-ms <ms> --stored-bytes <n> \
  --log-bytes <n> --storage-usd-gb-month <price> --logs-usd-gb-month <price>
$PY tools/build_readme.py
cd ..
```

## 11. Tag, destroy, evidence of CI and masking

Tag the released model. `<commit>` is the `headSha` of the release run:

```bash
gh.exe run list --workflow model-release.yml --branch main --limit 10 --json headSha,createdAt,url
git.exe tag -a model-triage-clf-<first 16 hex of artefact_sha256> -m "Brief 17 released model" <commit>
git.exe push origin model-triage-clf-<first 16 hex of artefact_sha256>
```

Destroy `17-serve` when the evidence is in Git. `backend.hcl` comes from `backend.hcl.example` (replace
`<ACCOUNT_ID>`) and is never committed. Read the plan before the apply; it cannot be undone. The
`package_keys` values are the object keys under `packages/17-serve/`; a destroy only needs both names to
be present.

```bash
cp -n brief-17/infra/17-serve/backend.hcl.example brief-17/infra/17-serve/backend.hcl
notepad.exe brief-17/infra/17-serve/backend.hcl
WSLENV=AWS_PROFILE AWS_PROFILE=tf-admin terraform.exe -chdir=brief-17/infra/17-serve \
  init -backend-config=backend.hcl -lockfile=readonly
WSLENV=AWS_PROFILE AWS_PROFILE=tf-admin terraform.exe -chdir=brief-17/infra/17-serve plan -destroy \
  -var 'package_keys={"rl-ds-model"="x","rl-ds-model-rollback"="x"}' -out=tfplan
WSLENV=AWS_PROFILE AWS_PROFILE=tf-admin terraform.exe -chdir=brief-17/infra/17-serve apply tfplan
rm brief-17/infra/17-serve/tfplan brief-17/infra/17-serve/backend.hcl
WSLENV=AWS_PROFILE AWS_PROFILE=rl-ds-operator .venv/Scripts/python.exe brief-17/tools/check_leftovers.py \
  --registry-bucket "rl-ds-registry-$ACCT-eu-north-1" --runs-bucket "rl-ds-runs-$ACCT-eu-north-1" \
  | tr -d '\r' > brief-17/results/detail/b17-leftovers.txt
```

Keep the item `alias#live` while Brief 18 needs it. Until the stack folder leaves `main`, the next run
of `terraform.yml` plans to create the stack again: reject that apply.

Last, the CI and masking evidence, then the security gate and the commit:

```bash
gh.exe run list --workflow ci.yml --branch main --limit 1 --json headSha,conclusion,url,createdAt \
  | tr -d '\r' > brief-17/results/detail/b17-ci.json
python3 brief-17/tools/mask_evidence.py --gate brief-17 --report brief-17/results/detail/b17-mask.json
```

A check is "met" in `validation/claims.yaml` only when its evidence file exists and shows the result.
The five understanding questions of `BRIEF.md` are yours to answer.
