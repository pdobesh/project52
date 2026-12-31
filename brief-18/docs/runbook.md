# Runbook of Brief 18: from apply to teardown

The commands were first written from the argument parsing of the scripts in `brief-18/`, before any run. What has run
since, and how it differed, is in `DECISIONS.md`. Order and rules: `PLAN.md`; the hashed rules: `plan/analysis-plan-v1.yaml`.

**"not verified here"** marks a step that uses a tool, workflow or resource of Brief 16. Its files were not read for
this runbook, so no command or argument is given. Ask the Brief 16 session.

## Conventions

- All commands are WSL bash. Each block starts with its own `cd`.
- `<profil>` is an owner profile whose name is not decided (open question 20). The text says which role it must be.
  One command, one profile, never `export`.
- `<python>` is a Python 3.12 on the Windows side with `boto3` and `numpy`. Which one, and from which lock file, is not
  decided (open question 20).
- Session commands use `~/.venvs/b18/bin/python`, as in the header of `ci/offline.sh`. The session identity is
  `claude-ro`, the default profile.
- `account` is a shell variable that is never printed. Do not paste AWS error messages anywhere: they can hold the
  account ID. Mask evidence before saving it (`tools/mask.py`, Brief 16; not verified here).

## Blockers to settle before the first step that needs them

|No.|Blocker|Stops|
|---|---|---|
|1|The plan has `TO_FILL` fields and `awaiting_owner` is not empty. The golden list of Brief 17 and both frozen task sets must exist before the tag.|step 4|
|2|The hashed plan wants a denied read as `rl-ds-ci-apply` **before** scoring. No job does that (open question 12). `holdout.custody` also writes nothing without the output of that read.|steps 17, 19|
|3|No profile is named for emptying the holdout bucket. The operator part of Brief 18 grants no listing of versions and no delete there.|step 24|
|4|The committed `triage-v1` has no `tasks.holdout.ndjson`, and its `manifest.json` has no `holdout_labels_sha256`. The owner generates the holdout outside any session (`ds-interfaces-v1.md`, "Holdout"; the command is Brief 16's, not verified here). This changes `SHA256SUMS`, so `taskset_sha256`: it must be on `main` before the plan is completed and tagged, and before Brief 17 hands over predictions.|steps 4, 16, 18|

## Order that must not be reversed

1. Complete plan, tag `plan-b18-v1`, then the first live call (smoke included) and the first drill.
2. Cut-offs from golden scores committed, then the first use of calibration labels.
3. Environment `ds-holdout`, then `holdout-score.yml` on `main`.
4. Certificate and policy, then the apply of `18-decide`, then holdout and drill.
5. SHA-256 of the label file compared, then the upload.
6. Upload, then the denied reads, then the one scoring run.
7. Offline drill committed, then the live replay.
8. Evidence saved and masked, then the destroy.
9. Brief 17 reports the end of its release drill, then `alias#live` is read.

## Part A: before and during the live run

### 1. Owner: merge the pull request of session A

- Precondition: CI green, `public-repo-security` without BLOCK.
- Action: GitHub, merge by rebase.
- Expected: the offline part of Brief 18 is on `main`.
- On failure: the session fixes the branch; nothing is merged past a red check.

### 2. Owner: environment `ds-holdout`

- Precondition: none. It must exist before step 13.
- Action: GitHub, Settings, Environments: name `ds-holdout`, the owner as required reviewer, `main` only, no admin
  bypass.
- Expected: the environment is listed with these three settings.
- On failure: do not merge `holdout-score.yml`.

### 3. Owner: bootstrap, `16-base`, probe wave 2 (not verified here)

- Precondition: the parts in `brief-18/bootstrap/` and `brief-18/probe.yaml` are on `main`.
- Action: apply the bootstrap and `16-base`, then run probe wave 2 as `rl-ds-operator`, with the tools and runbooks of
  Brief 16.
- Expected: the three roles of `bootstrap/roles.yaml` exist; the queue, `rl-ds-locks` and `rl-ds-budget` exist; the
  test `b18-one-reader-bucket-policy` is "go" (the object is readable before the policy and not after it).
- On failure: a "no-go" changes the design of `infra/18-decide/holdout.tf`; stop and tell the session.

### 4. Session, then owner: complete the plan and tag it

- Precondition: `triage-v1` and `triage-llm-v1` frozen, `golden-ids-v1.txt` handed over, the owner has approved the
  prompt, the temperature, the smoke limit and the replay settings (`plan/README.md`).

```bash
cd /mnt/c/pokusy/project52/brief-18
~/.venvs/b18/bin/python -m b18_live.request        # prompt_sha256 and config_hash for the plan
~/.venvs/b18/bin/python -m plan.planfile write
~/.venvs/b18/bin/python -m plan.planfile check
```

- Expected: `the plan is complete and matches the files`.
- On failure: exit 1 lists each missing field; fill it and repeat. No tag while the list is not empty.
- Then: pull request, merge; the owner tags the commit **on `main`** as `plan-b18-v1`.

### 5. Owner: smoke run (not verified here)

- Precondition: tag `plan-b18-v1`; steps 3 and 4 done; no other queue running, also not that of `project51`.
- Action: GitHub Actions, `evals-live.yml`, inputs `brief`, `suite`, `resume_run_id`. `brief-18/evals/run_live.sh`
  accepts the suites `smoke` and `llm-samples`; the exact input values of the workflow are Brief 16's.
- Expected: 40 samples of the split `development`.
- On failure: "refused, no call was made" lists what differs from the plan. Exit code 75: start again with the same
  `resume_run_id`.

### 6. Owner or session: pull and check the smoke rows

- Action: pull with `brief-16/tools/pull_results.py` (not verified here) into
  `brief-18/results/b18-smoke.ndjson` and `brief-18/results/detail/b18-smoke.predictions.ndjson`.

```bash
cd /mnt/c/pokusy/project52/brief-18
~/.venvs/b18/bin/python -m b18_live.complete smoke
```

- Expected: `complete: 40 result lines, 40 predictions`; at least 36 readable answers.
- On failure: exit 1 names the finding. Do not start step 7. A change of the prompt or configuration after the tag
  needs plan version 2 and a new tag.

### 7. Owner: live run `llm-samples`; then pull and check

- Precondition: step 6 passed. 1,600 calls, about 3.3 hours of queue.
- Action: as step 5 with the suite `llm-samples`; then pull as in step 6 (not verified here).

```bash
cd /mnt/c/pokusy/project52/brief-18
~/.venvs/b18/bin/python -m b18_live.complete llm-samples
```

- Expected: `complete: 1600 result lines, 1600 predictions`.
- On failure: exit code 75 or an expired session: start again with `resume_run_id`. Never start a second run without
  it.

## Part B: certificate, stack, holdout, drill

### 8. Session: check `alias#live` and pin the hand-overs

- Precondition: Brief 17 has reported the end of its release drill and handed over
  `brief-17/handover/predictions-v1.ndjson`; step 7 done.

```bash
cd /mnt/c/pokusy/project52
aws.exe dynamodb get-item --region eu-north-1 --table-name rl-ds-registry \
  --key '{"model_id":{"S":"<model_id>"},"item_id":{"S":"alias#live"}}'
```

- `<model_id>` is the `model_id` of the lines of the arm `model`. The sort key name `item_id` comes from
  `holdout/score.py`; it is not in the interfaces and is not verified against `16-base`.
- Expected: `artefact_sha256` equals that of the arm `model` in the predictions, `state` is `live`.
- On failure: stop. Ask Brief 17; do not certify predictions of another model.

### 9. Session: cut-offs, before any calibration label

```bash
cd /mnt/c/pokusy/project52/brief-18
~/.venvs/b18/bin/python tools/pick_cutoffs.py \
  --taskset-dir ../brief-16/fixtures/labsim/v1/triage-v1 \
  --predictions ../brief-17/handover/predictions-v1.ndjson \
  --golden-ids ../brief-17/handover/golden-ids-v1.txt
```

- Precondition: step 8. The plan and the output keep their defaults (`plan/analysis-plan-v1.yaml`,
  `policy/cutoffs-v1.json`).
- Expected: six lines `cut-off <value>: <n> of 200 golden tasks pass`. A warning means the first cut-off cannot be
  accepted.
- On failure: exit 2 prints the reason. The file is written once; `--check` recomputes it.
- Then: commit `policy/cutoffs-v1.json` **before** step 10.

### 10. Session: certificate and final policy

```bash
cd /mnt/c/pokusy/project52/brief-18
~/.venvs/b18/bin/python -m b18_certify.run \
  --taskset-dir ../brief-16/fixtures/labsim/v1/triage-v1 \
  --predictions ../brief-17/handover/predictions-v1.ndjson \
  --golden-ids ../brief-17/handover/golden-ids-v1.txt
```

- Precondition: the commit of step 9. This is the one look at the calibration labels.
- Expected: one headline, either `certified at X = 0.1: ...` or `nothing certified, escalate everything ...`, and the
  files `policy/policy-v1.json`, `results/certificate-v1.json`, `results/b18-certificate.ndjson`,
  `results/detail/calibration-report-v1.json`.
- On failure: exit 2 writes nothing. If a certificate exists the tool refuses; add `--check` to the same command to
  recompute it (`unchanged`).

### 11. Session: LLM leg (description)

```bash
cd /mnt/c/pokusy/project52/brief-18
~/.venvs/b18/bin/python -m b18_certify.llm --baselines ../brief-17/handover/predictions-v1.ndjson
```

- Precondition: steps 7 and 10.
- Expected: a sentence that starts `LLM leg, description only`; the leg is added to `results/certificate-v1.json`.
- On failure: `refused, nothing written` names the finding. `--allow-missing` only when the call cap is used up.

### 12. Session: check the stack

```bash
cd /mnt/c/pokusy/project52/brief-18/infra/18-decide
terraform.exe fmt -check -recursive
terraform.exe init -backend=false -lockfile=readonly
terraform.exe validate
terraform.exe test
```

For the plan summary, with `backend.hcl` filled from `backend.hcl.example` (kept out of Git). The key is a placeholder,
so the plan says nothing about the code in the packages:

```bash
cd /mnt/c/pokusy/project52/brief-18/infra/18-decide
terraform.exe init -reconfigure -lockfile=readonly -backend-config=backend.hcl
key="packages/18-decide/$(printf '0%.0s' {1..64}).zip"
terraform.exe plan -lock=false -var="package_keys={\"rl-ds-audit\":\"$key\",\"rl-ds-decide\":\"$key\"}"
```

- Expected: all checks pass; give the owner the counts created, changed, destroyed and a monthly cost estimate.
- On failure: fix the stack. A plan that destroys or replaces `rl-ds-holdout-reads` is a stop.

### 13. Owner: workflow and ADR

- Precondition: step 2; step 12.
- Action: accept ADR 0002 (it names the one job with `id-token: write`); approve copying
  `handover/holdout-score.yml` to `.github/workflows/`; merge the pull request with it, the stack and the final policy.
- The mode `claims` also needs `tools/oidc_env.sh --claims-only` of Brief 16 (not verified here).
- Expected: the workflow `holdout-score` is listed on `main`.
- On failure: do not merge; without an accepted ADR the workflow stays in `handover/`.

### 14. Owner: apply `18-decide` (not verified here)

- Precondition: step 13; the final `policy/policy-v1.json` is on `main`, because `tools/build_package.sh` packs it.
- Action: apply through `terraform.yml` of Brief 16 and approve the environment `ds`.
- Expected: two functions, the rule `rl-ds-audit`, two tables, the bucket, the alarm; the mode is `escalate_all`.
- On failure: read the job log; do not apply locally with another role.

### 15. Owner: print the claims

- Action: GitHub Actions, `holdout-score`, run on `main` with `mode = claims`; approve `ds-holdout`.
- Expected: `aud`, `sub`, `ref` and `job_workflow_ref` match the trust policy of `rl-ds-ci-holdout`. No role is
  assumed, no label read.
- On failure: a difference means a new apply of the bootstrap before any scoring.

### 16. Owner: compare and upload the labels

Precondition: step 14. The label file lies outside the checkout. The profile must be `rl-ds-operator`.

```bash
cd /mnt/c/pokusy/project52
file="/mnt/c/<folder outside the checkout>/labels.holdout.ndjson"
sha256sum "$file"
grep -o '"holdout_labels_sha256": *"[0-9a-f]*"' brief-16/fixtures/labsim/v1/triage-v1/manifest.json
```

Both hashes must be equal. Only then:

```bash
cd /mnt/c/pokusy/project52
file="/mnt/c/<folder outside the checkout>/labels.holdout.ndjson"
account=$(WSLENV=AWS_PROFILE AWS_PROFILE=<profil> aws.exe sts get-caller-identity --query Account --output text | tr -d '\r')
WSLENV=AWS_PROFILE AWS_PROFILE=<profil> aws.exe s3api put-object --region eu-north-1 \
  --bucket "rl-ds-holdout-$account-eu-north-1" --key labsim/triage-v1/labels.holdout.ndjson \
  --body "$(wslpath -w "$file")" --checksum-algorithm SHA256
```

- Expected: an answer with `VersionId` (keep it for step 17) and `ChecksumSHA256`.
- On failure: with different hashes do not upload. The scoring needs a stored single-part SHA-256, so upload only in
  this way. A second upload makes a second version.

### 17. Owner: denied reads, before scoring

```bash
cd /mnt/c/pokusy/project52/brief-18
account=$(WSLENV=AWS_PROFILE AWS_PROFILE=<profil> aws.exe sts get-caller-identity --query Account --output text | tr -d '\r')
mkdir -p /mnt/c/pokusy/b18-logs
WSLENV=AWS_PROFILE:HOLDOUT_BUCKET AWS_PROFILE=<profil> HOLDOUT_BUCKET="rl-ds-holdout-$account-eu-north-1" \
  <python> -m holdout.check_denied_read --role rl-ds-operator --version-id <VersionId of step 16> \
  > /mnt/c/pokusy/b18-logs/denied-operator.json
echo "exit $?"
cat /mnt/c/pokusy/b18-logs/denied-operator.json
```

- Expected: `exit 0`; `current_version` and `named_version` are each `denied_by_bucket_policy`. Keep the file for
  step 19.
- On failure: exit 1 (a read went through): do not score, add a row to `plan/deviations.md`. Exit 2: unclear, for
  example other credentials or a refusal whose reason is not named; find out why first. The class
  `denied_by_identity_policy` means that AWS named a deny in a policy of the role itself: the read is refused, but
  the bucket policy is not shown to work. It does not count; the owner decides what evidence replaces it.
- **Read as `rl-ds-ci-apply`: no command can be written.** The tool accepts `--role rl-ds-ci-apply`, but that role is
  assumed only from `terraform.yml` and the job does not exist (blocker 2).

### 18. Owner: score once, then try again

- Precondition: steps 15 to 17, both denied reads. The session repeats step 8 just before. Inputs:

```bash
cd /mnt/c/pokusy/project52/brief-18
~/.venvs/b18/bin/python -c 'import json; print(json.load(open("policy/policy-v1.json"))["artefact_sha256"])'
~/.venvs/b18/bin/python -c 'import json; print(json.load(open("results/certificate-v1.json"))["policy_sha256"])'
```

Local check of the same two values, no AWS and no label:

```bash
cd /mnt/c/pokusy/project52/brief-18
ARTEFACT_SHA256=<first value> POLICY_SHA256=<second value> ~/.venvs/b18/bin/python -m holdout.score precheck
```

- Action: run `holdout-score` with `mode = score`, `artefact_sha256`, `policy_sha256`; approve `ds-holdout`. Note the
  printed `sha256` and `run_id`.
- Expected: `stage=claim status=written`, `stage=publish status=done sha256=...`, `stage=copy status=done`.
- On failure, by exit code: 4 stopped before the read, fix and start again; 5 the read is used up and there is no
  score, do not repeat, record "not met" and a deviation row; 6 the score is printed but not copied to S3 (step 19
  takes it from the log, so it still works).
- Then: **start the same run a second time** and approve it. Expected: exit 3,
  `status=refused code=already_read labels_read=0`.

### 19. Session: save the score from the job log, read it, write the custody record

Save the logs of both runs into a folder outside the checkout. `holdout.save_score` takes the score file out of the log
of the scoring run, byte for byte; no AWS read is needed.

```bash
cd /mnt/c/pokusy/project52/brief-18
mkdir -p /mnt/c/pokusy/b18-logs
gh.exe run view <GitHub run id of the scoring> --log > /mnt/c/pokusy/b18-logs/score.log
gh.exe run view <GitHub run id of the refused run> --log > /mnt/c/pokusy/b18-logs/refused.log
~/.venvs/b18/bin/python -m holdout.save_score /mnt/c/pokusy/b18-logs/score.log
~/.venvs/b18/bin/python -m holdout.reading results/holdout-score-v1.json --sha256 <sha256 of step 18>
```

- Expected: `save_score` prints the SHA-256 of step 18 and writes `results/holdout-score-v1.json`; `reading` prints a
  sentence about the certificate and the count of the released model.
- On failure: `save_score: nothing written` (no block with the printed hash, or another file already there),
  `the file is not the one the job wrote`, or a figure that does not follow: never edit the file and never read the
  holdout again; record it in `plan/deviations.md`.

Then the custody record. It also runs the leak scan over the score, both logs and whatever `--scan` names.

```bash
cd /mnt/c/pokusy/project52/brief-18
~/.venvs/b18/bin/python -m holdout.custody \
  --second-start /mnt/c/pokusy/b18-logs/refused.log \
  --denied /mnt/c/pokusy/b18-logs/denied-operator.json \
  --denied <saved output of the read as rl-ds-ci-apply> \
  --scan /mnt/c/pokusy/b18-logs/score.log
```

- Expected: exit 0, `custody: all checks held`, and `results/detail/holdout-custody-v1.json`.
- On failure: exit 1: the file is written and names the check that did not hold; a leak finding stops the commit, tell
  the owner. Exit 2: nothing written, one piece of evidence is missing; until blocker 2 is settled this is the case.

### 20. Session: offline drill, committed before the replay

The path of `--out` is not fixed anywhere; this one is a proposal.

```bash
cd /mnt/c/pokusy/project52
~/.venvs/b18/bin/python brief-18/ops/replay.py offline \
  --taskset brief-16/fixtures/labsim/v1/triage-v1 \
  --predictions brief-17/handover/predictions-v1.ndjson \
  --policy brief-18/policy/policy-v1.json \
  --out brief-18/results/detail/b18-drill-offline.json
```

- Expected: the file holds 40 streams. Commit it. Check that drill streams reach an alarm before the owner replays.
- On failure: `replay: ...` names the missing prediction lines; fix the hand-over, not the script.

### 21. Owner: live replay

Precondition: steps 14 and 20. The profile must be `rl-ds-operator`. `--work` lies outside Git.

**The owner's computer cannot assume `rl-ds-operator`; run `send` in AWS CloudShell** (`eu-north-1`), with the profile
`rl-ds-operator` configured there, a clone in `~/p18` and the venv `~/b18-venv` of `brief-16/requirements-live.txt`.
`send` also needs numpy, which that file does not hold. Run on 2026-12-31. After CloudShell has closed, install
`python3.12` again (`sudo dnf install -y python3.12`): the venv stays, the interpreter does not.

```bash
cd ~/p18 && git checkout -q main && git pull --ff-only
awk '/^numpy==/{p=1;print;next} p&&/^[A-Za-z]/{exit} p' brief-18/requirements.txt > ~/b18-numpy.txt
~/b18-venv/bin/pip install --require-hashes --no-deps -r ~/b18-numpy.txt
mkdir -p ~/b18-work
AWS_PROFILE=rl-ds-operator ~/b18-venv/bin/python brief-18/ops/replay.py send \
  --taskset brief-16/fixtures/labsim/v1/triage-v1 \
  --predictions brief-17/handover/predictions-v1.ndjson \
  --policy brief-18/policy/policy-v1.json \
  --golden brief-17/handover/golden-ids-v1.txt \
  --work ~/b18-work
```

CloudShell ends a session after 20 to 30 minutes without input: press Enter from time to time. Then
`tar czf ~/b18-work.tgz -C ~ b18-work`, download it with "Actions, Download file" and unpack it outside Git.

The same command for a computer that can assume the role:

```bash
cd /mnt/c/pokusy/project52
mkdir -p /mnt/c/pokusy/b18-work
WSLENV=AWS_PROFILE AWS_PROFILE=<profil> <python> brief-18/ops/replay.py send \
  --taskset brief-16/fixtures/labsim/v1/triage-v1 \
  --predictions brief-17/handover/predictions-v1.ndjson \
  --policy brief-18/policy/policy-v1.json \
  --golden brief-17/handover/golden-ids-v1.txt \
  --work "$(wslpath -w /mnt/c/pokusy/b18-work)"
```

Options: `--limit N` (streams now), `--max-minutes` (default 50; no new stream after that).

- Expected: one line `<stream_id>: complete` per stream and at the end `40 of 40 streams finished`. The run is
  estimated at 80 to 100 minutes, so start the same command again until it says 40.
- On failure: after `stopped; start the same command again to continue`, do so. A stream that is not valid after 3
  attempts stops the drill; keep the work folder and report it. Never delete attempt files.

### 22. Session: report with the digest record; then the call counter

```bash
cd /mnt/c/pokusy/project52
~/.venvs/b18/bin/python brief-18/ops/replay.py report \
  --taskset brief-16/fixtures/labsim/v1/triage-v1 \
  --policy brief-18/policy/policy-v1.json \
  --offline brief-18/results/detail/b18-drill-offline.json \
  --work /mnt/c/pokusy/b18-work \
  --rows brief-18/results/b18-drill.ndjson \
  --out brief-18/results/detail/b18-drill.json
```

- Expected: a JSON summary with `equal_offline` 40. `report` itself writes
  `results/detail/b18-digest-check.json` beside `--out` (another place: `--digest-out`), with listed fields only:
  `escalated` is true and the record has the reason `model_digest_mismatch`. Do not copy the file of the work folder
  over it.
- On failure: a live position that differs is a finding, not a reason to repeat. `no digest-check.json in --work` means
  that no complete stream ended without an alarm: B18-C7 stays "not met".

Call counter, after the last live run. By the owner as `rl-ds-operator`, or with `claude-ro` if that identity may read
the table; neither right is verified here.

```bash
cd /mnt/c/pokusy/project52/brief-18
WSLENV=AWS_PROFILE AWS_PROFILE=<profil> <python> ops/read_budget.py
```

- Expected: `<n> calls counted`, at most 2,000, and `results/detail/b18-budget.json`.
- On failure: `read_budget: nothing written` with an error code, or no count for `brief-18`: B18-C8 stays "not met".

### 23. Session and owner: documents

```bash
cd /mnt/c/pokusy/project52/brief-18
~/.venvs/b18/bin/python tools/readme_tables.py
~/.venvs/b18/bin/python tools/readme_tables.py --check
PYTHON=~/.venvs/b18/bin/python bash ci/offline.sh
```

- Then: `DECISIONS.md`, `TALK.md`, `validation/claims.yaml`, the gate, pull request; the owner merges. A check without
  evidence stays "not met".

## Part C: teardown

**From AWS CloudShell** (`eu-north-1`), if the owner's computer cannot run steps 24 to 26: the same steps with the
console identity, that is with no `AWS_PROFILE`. Run on 2026-12-31 (`results/detail/b18-teardown.txt`). Preconditions: the evidence of the live replay and
`results/holdout-score-v1.json` are in `main`, and `18-decide` is in `RETIRED` of `brief-16/ops/stack.sh`, otherwise
the next push plans the stack again. Do not paste any output of step 25 (plan or errors): it holds the account ID.

Step 24, empty the holdout bucket. First the checks:

```bash
cd ~/p18 && git checkout -q main && git pull --ff-only
grep -q '^readonly RETIRED=.*18-decide' brief-16/ops/stack.sh && echo retired
sudo dnf install -y python3.12
AWS_CLI=aws python3.12 brief-18/tools/check_leftovers.py --before
AWS_CLI=aws bash brief-18/tools/teardown.sh
```

Go on only after `retired`, `everything is there` and the number of versions. This cannot be undone:

```bash
AWS_CLI=aws bash brief-18/tools/teardown.sh --delete-all-versions-of holdout
```

Step 25, destroy the stack. Terraform 1.17.0 and its providers go to `/tmp`, the home folder is too small:

```bash
base=https://releases.hashicorp.com/terraform/1.17.0
mkdir -p /tmp/tf18 && cd /tmp/tf18
curl -fsSLO "$base/terraform_1.17.0_linux_amd64.zip" && curl -fsSLO "$base/terraform_1.17.0_SHA256SUMS"
sha256sum -c --ignore-missing terraform_1.17.0_SHA256SUMS && unzip -o terraform_1.17.0_linux_amd64.zip terraform
cd ~/p18
```

Go on only after `terraform_1.17.0_linux_amd64.zip: OK`.

```bash
account=$(aws sts get-caller-identity --query Account --output text)
export TF_DATA_DIR=/tmp/tf18/data
/tmp/tf18/terraform -chdir=brief-18/infra/18-decide init -lockfile=readonly \
  -backend-config="bucket=tfstate-$account-eu-north-1" \
  -backend-config="key=project52/brief-18/18-decide/terraform.tfstate" \
  -backend-config="region=eu-north-1" -backend-config="encrypt=true" -backend-config="use_lockfile=true"
key="packages/18-decide/$(printf '0%.0s' {1..64}).zip"
/tmp/tf18/terraform -chdir=brief-18/infra/18-decide destroy \
  -var="package_keys={\"rl-ds-audit\":\"$key\",\"rl-ds-decide\":\"$key\"}"
```

Read the list before `yes`: it must hold only resources of `18-decide`.

Step 26, what is left (expected `nothing is left`):

```bash
AWS_CLI=aws python3.12 brief-18/tools/check_leftovers.py
```

The steps below are the same for a computer with local profiles.

### 24. Owner: empty the holdout bucket

- Precondition: `results/holdout-score-v1.json` is in `main`, evidence is saved and masked (open question 11).

```bash
cd /mnt/c/pokusy/project52
WSLENV=AWS_PROFILE AWS_PROFILE=<profil> python3 brief-18/tools/check_leftovers.py --before
WSLENV=AWS_PROFILE AWS_PROFILE=<profil> bash brief-18/tools/teardown.sh
WSLENV=AWS_PROFILE AWS_PROFILE=<profil> bash brief-18/tools/teardown.sh --delete-all-versions-of holdout
```

- Expected: `everything is there`; then the number of versions; then it asks to type `delete <total>` and ends with
  `The holdout bucket is empty.`
- On failure: exit 2 of the first command means a check could not run, not that something is gone. "something is still
  in the bucket": run again. Which profile may do the delete is blocker 3.

### 25. Owner: destroy the stack, locally

As in ADR 0002. CI cannot do it.

```bash
cd /mnt/c/pokusy/project52
WSLENV=AWS_PROFILE AWS_PROFILE=<profil> terraform.exe -chdir=brief-18/infra/18-decide init -lockfile=readonly -backend-config=backend.hcl
key="packages/18-decide/$(printf '0%.0s' {1..64}).zip"
WSLENV=AWS_PROFILE AWS_PROFILE=<profil> terraform.exe -chdir=brief-18/infra/18-decide destroy \
  -var="package_keys={\"rl-ds-audit\":\"$key\",\"rl-ds-decide\":\"$key\"}"
```

- Expected: Terraform lists only resources of `18-decide`; confirm; the destroy completes.
- On failure: read the error without pasting it; a non-empty bucket means step 24 again.

### 26. Owner: check what is left

```bash
cd /mnt/c/pokusy/project52
WSLENV=AWS_PROFILE AWS_PROFILE=<profil> python3 brief-18/tools/check_leftovers.py
```

- Expected: exit 0, `nothing is left`. Object counts under `rl-ds-runs` and `rl-ds-registry` are listed; they go with
  `16-base`.
- On failure: exit 3, something is left: repeat step 25 or remove it by name. Exit 2: unknown; do not report it as
  gone.
