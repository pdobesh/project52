# Owner runbook: the remaining steps of Brief 17

Only the owner runs the AWS and GitHub steps. Commands are WSL bash and start at the root of the
checkout (`cd /mnt/c/pokusy/project52`). No command has been run yet. Never paste an account ID into a
file of the repository; mask output with `python3 brief-17/tools/mask_evidence.py`.

Set once per shell (plain variables, not exported; the value is never printed):

```bash
cd /mnt/c/pokusy/project52
ACCT=$(WSLENV=AWS_PROFILE AWS_PROFILE=rl-ds-operator aws.exe sts get-caller-identity \
  --query Account --output text | tr -d '\r')
PY=~/.venvs/b17/bin/python   # requirements.txt, requirements-jobs.txt and requirements-serve.txt
```

Tools that call AWS use `.venv/Scripts/python.exe` (see `brief-16/docs/runbook-probe.md`, "Prepare
once"). Tools that write hashed files use `$PY` in WSL.

## 0. Before anything

1. Answer the open plan questions. **13**: `rl-ds-ci-train` reads `models/`, `rl-ds-operator` invokes
   `rl-ds-model:live` (without it, step 8 needs `tf-admin` and a rerun of `train` fails after a complete
   upload). **14**: cascade quantile and `temperature`. **15**: the "other branch" tamper case. Plan
   questions 9 (switch off after the first apply) and 12 (two alarms) are also still listed as open.
2. Run the security gate, then decide on the pull request of branch `brief-17` into `main`
   (`model-release.yml` must not reach `main` before step 1 of section 1).

## 1. Permissions and probe

1. Create the environments (`ds`, `ds-release`: you as required reviewer, `main` only, no admin bypass,
   "Prevent self-review" off) and the secret `ACCOUNT_ID`, as in
   `brief-16/docs/runbook-first-push.md`, sections 1 to 3. An environment that a workflow names but
   that does not exist is created **without** a reviewer.
2. Probe wave 1 (reads only), before the bootstrap:

   ```bash
   WSLENV=AWS_PROFILE AWS_PROFILE=tf-admin .venv/Scripts/python.exe brief-16/tools/probe_ds.py --wave 1 --run
   ```

3. Merge the permissions hand-in (`brief-17/bootstrap/`) and apply `brief-16/bootstrap` with the parts
   of all briefs, as the Brief 16 runbooks say. Then `16-base`.
4. Probe wave 2, which creates and deletes test resources:

   ```bash
   WSLENV=AWS_PROFILE AWS_PROFILE=rl-ds-operator .venv/Scripts/python.exe brief-16/tools/probe_ds.py \
     --wave 2 --run --allow-writes --allow-costs
   ```

   Test 7 (token claims and attestation) is the first `demo` run of step 4 below.

## 2. Pin the frozen sets and tag the plan

A session can prepare the files; you review and tag.

Before you start, `triage-v1` must have its `holdout` split: you run the generator with the secret seed
outside any session and commit `tasks.holdout.ndjson` (`ds-interfaces-v1.md`, "Holdout"). The labels go
only to the holdout bucket. Without the split the release fails at the hand-over, after the promotion.

1. Merge `main` into `brief-17`, so that `brief-16/fixtures/labsim/v1/` is present.
2. Add `triage-v1` and `triage-llm-v1` (path `../brief-16/fixtures/labsim/v1/<id>`, `taskset_sha256`
   from the manifest) to `brief-17/config/tasksets.lock.json`, and the same hashes to the plan.
3. Draw the golden list (reads task lines only):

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
   git.exe tag -a plan-b17-v1 -m "Brief 17 release plan v1" main
   git.exe push origin plan-b17-v1
   mkdir -p brief-17/results/detail
   git.exe show -s --format='plan-b17-v1 %H %cI' 'plan-b17-v1^{commit}' | tr -d '\r' \
     > brief-17/results/detail/b17-plan-tag.txt
   ```

   A later change of the plan is a new version, a new tag and a row in `plan/deviations.md`.

## 3. Deploy the stack `17-serve`

Needs steps 1 and 2 done and `terraform.yml` able to build the packages. Merge to `main`, read the
masked plan and the cost estimate, approve the environment `ds`. Then turn the switch on:

```bash
WSLENV=AWS_PROFILE AWS_PROFILE=rl-ds-operator aws.exe ssm put-parameter --region eu-north-1 \
  --name /rl/ds/model/enabled --type String --value true --overwrite
```

## 4. Skeleton demo

```bash
gh.exe workflow run model-release.yml --ref main -f mode=demo
```

Read the `train` job (claims of the token, attestation: probe test 7), then approve `ds-release`. Keep
the masked job output with the model evidence ID, the version number and the inference-log key.

## 5. Live calls (evals-live.yml)

One run at a time, never beside the queue of `project51`. The winning prompt and every prompt file
must be on `main` before the run.

```bash
gh.exe workflow run evals-live.yml --ref main -f brief=17 -f suite=prompt-dev-00
gh.exe workflow run evals-live.yml --ref main -f brief=17 -f suite=prompt-dev-01
```

After exit code 75 add `-f resume_run_id=<run_id>`. Download each finished run:

```bash
WSLENV=AWS_PROFILE AWS_PROFILE=rl-ds-operator .venv/Scripts/python.exe \
  brief-16/tools/pull_results.py runs/brief-17/<run_id>/
```

Select the prompt from all iterations so far. `tuning_finished` must be true (two iterations without
improvement, or ten); otherwise add the next `prompt-NN.txt` and run `prompt-dev-NN`.

```bash
cd /mnt/c/pokusy/project52/brief-17
$PY -m evals.select_prompt results/b17-prompt-dev-[0-9][0-9].ndjson   # the smoke suite 00 is ignored
cd ..
```

Merge `evals/prompt-lock.json` to `main`. The scoreboard also waits for the tag `plan-b18-v1`:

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

```bash
gh.exe workflow run model-release.yml --ref main -f mode=release
```

Read p0 next to the rules share in the `train` summary, then approve `ds-release`. Tell Brief 18 that
no other model will be released until it has scored the holdout.

## 7. Download the release log and hand over

`pull_results.py` takes only result lines, so copy the folder, to a place outside the repository:

```bash
RUN=<run_id of the release>
WSLENV=AWS_PROFILE AWS_PROFILE=rl-ds-operator aws.exe s3 cp --recursive \
  "s3://rl-ds-runs-$ACCT-eu-north-1/release-log/$RUN/" "../b17-release-log/$RUN/"
cp "../b17-release-log/$RUN/predictions-v1.jsonl" brief-17/handover/predictions-v1.ndjson
cp "../b17-release-log/$RUN/inference-log.jsonl" brief-17/handover/inference-log-sample-v1.ndjson
python3 brief-17/tools/write_drill_results.py --release "../b17-release-log/$RUN"
```

Add the `llm` rows of the scoreboard run (once, after step 5). The tool reads
`results/detail/b17-scoreboard.predictions.ndjson` and needs `evals/prompt-lock.json`; it refuses an
incomplete or foreign file and then leaves the handover file as it was.

```bash
python3 brief-17/tools/append_llm_predictions.py
```

Save the manifest, the verification output of the job and the evidence ID. Run the security gate,
commit and merge `results/` and `handover/`: the drill reads `results/detail/b17-release.json` from
`main`.

## 8. Refusals and switch drill

The bucket policy lets only `rl-ds-ci-train` write `models/`, so the write-once refusal is taken under
`probe/`, which only the operator writes; the `update-item` needs `tf-admin`. The first upload there
succeeds, the second must be refused with `PreconditionFailed`. The `update-item` must be refused
with `ConditionalCheckFailedException`. `AccessDenied` shows neither and does not count.

```bash
BUCKET="rl-ds-registry-$ACCT-eu-north-1"
KEY="probe/b17-write-once-$(date -u +%Y%m%dT%H%M%SZ)"
{
  WSLENV=AWS_PROFILE AWS_PROFILE=rl-ds-operator aws.exe s3api put-object --region eu-north-1 \
    --bucket "$BUCKET" --key "$KEY" --if-none-match '*' > /dev/null &&
  WSLENV=AWS_PROFILE AWS_PROFILE=rl-ds-operator aws.exe s3api put-object --region eu-north-1 \
    --bucket "$BUCKET" --key "$KEY" --if-none-match '*'
  WSLENV=AWS_PROFILE AWS_PROFILE=tf-admin aws.exe dynamodb update-item --region eu-north-1 \
    --table-name rl-ds-registry --key '{"model_id":{"S":"triage-clf"},"item_id":{"S":"alias#live"}}' \
    --update-expression 'SET updated_at = updated_at' --condition-expression '#r = :r' \
    --expression-attribute-names '{"#r":"revision"}' \
    --expression-attribute-values '{":r":{"N":"-1"}}'
} 2>&1 | tr -d '\r' | python3 brief-17/tools/mask_evidence.py > brief-17/results/detail/b17-conditional.txt
```

Switch drill. It turns the switch off and on
again and must show at most 10 seconds:

```bash
WSLENV=AWS_PROFILE AWS_PROFILE=rl-ds-operator .venv/Scripts/python.exe brief-17/tools/switch_drill.py \
  brief-16/fixtures/labsim/v1/triage-v1/tasks.ndjson
```

## 9. Rollback drill

About two and a half hours (estimate); one approval.

```bash
gh.exe workflow run model-release.yml --ref main -f mode=drill
```

Resuming is switched off: the job refuses `drill_set` and `resume_from`, because `resume_from` is not
checked against the stored results. After a stop, start a new drill. The stopped one stays in
`release-log/`. Download it too and record it, so that the README names it:
`python3 brief-17/tools/write_drill_results.py --stopped ../b17-release-log/<run_id>`.
Download the run folder of the finished drill as in step 7 (`RUN=...`), then:

```bash
python3 brief-17/tools/write_drill_results.py ../b17-release-log/<run_id> [../b17-release-log/<run_id> ...]
```

Then tell Brief 18 that the drill has ended.

## 10. Offline scoreboard, cost and README

Download the released `model.onnx` outside the repository and check its hash. `oof.jsonl` and the
release log come from step 7. Step 9 changes `RUN`, so set it back to the release run first.

```bash
RUN=<run_id of the release>
WSLENV=AWS_PROFILE AWS_PROFILE=rl-ds-operator aws.exe s3 cp \
  "s3://rl-ds-registry-$ACCT-eu-north-1/models/triage-clf/$SHA/model.onnx" ../b17-release-log/model.onnx
cd /mnt/c/pokusy/project52/brief-17
$PY tools/score_offline.py --model ../../b17-release-log/model.onnx \
  --oof "../../b17-release-log/$RUN/oof.jsonl" --llm results/b17-scoreboard.ndjson
$PY tools/leakage.py
```

`cost.py` needs measured numbers: the mean billed duration from the `REPORT` lines of
`/aws/lambda/rl-ds-model`, stored bytes of the bucket prefixes, bytes of the log groups, and the storage
and log prices of `eu-north-1` from the price pages.

```bash
$PY tools/cost.py --release-log "../../b17-release-log/$RUN" --billed-ms <ms> --stored-bytes <n> \
  --log-bytes <n> --storage-usd-gb-month <price> --logs-usd-gb-month <price>
$PY tools/build_readme.py
cd ..
```

## 11. Tag, destroy, evidence of CI and masking

Tag the released model:

```bash
git.exe tag -a model-triage-clf-<first 16 hex of artefact_sha256> -m "Brief 17 released model" <commit>
git.exe push origin model-triage-clf-<first 16 hex of artefact_sha256>
```

Destroy `17-serve` when the evidence is in Git. `backend.hcl` comes from `backend.hcl.example` and is
never committed. Read the plan before the apply; it cannot be undone. The `package_keys` values are
the object keys under `packages/17-serve/`; a destroy only needs both names to be present.

```bash
WSLENV=AWS_PROFILE AWS_PROFILE=tf-admin terraform.exe -chdir=brief-17/infra/17-serve \
  init -backend-config=backend.hcl -lockfile=readonly
WSLENV=AWS_PROFILE AWS_PROFILE=tf-admin terraform.exe -chdir=brief-17/infra/17-serve plan -destroy \
  -var 'package_keys={"rl-ds-model"="x","rl-ds-model-rollback"="x"}' -out=tfplan
WSLENV=AWS_PROFILE AWS_PROFILE=tf-admin terraform.exe -chdir=brief-17/infra/17-serve apply tfplan
rm brief-17/infra/17-serve/tfplan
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
