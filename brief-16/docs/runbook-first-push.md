# Runbook: from today to the first running stack

**Done on 2026-12-27 to 2026-12-29.** Kept as the record of the order; the state described below is the old one.

Only the owner does the steps below, except the commit in step 1, which a session makes on the owner's word. Commands
are WSL bash. State described: 2026-12-25. Nothing here has run yet: no workflow is on GitHub, no role of this lab is
in AWS, and no stack was planned against the account.

The order matters: when a workflow names an environment that does not exist, GitHub creates it **without a reviewer**,
and `terraform.yml` starts by itself on a push to `main`.

## Waits for your decision before the first apply

|#|Decision|Blocks|
|---|---|---|
|A|Commit with the gate verdict WARN (no BLOCK). Recommended: on `main`, by explicit paths, like the other briefs; `CLAUDE.md` asks for a branch per brief after the first push, and the files are uncommitted in the shared checkout|the push|
|B|Accept `docs/adr/0002-oidc-jobs.md`, including the limit that build scripts run in jobs that may ask for a token|the push|
|C|Merge `brief-17` first, or apply the bootstrap without it. Without it there is no `rl-ds-fn-probe`: probe tests 1, 3 and 5 cannot run, and the bootstrap needs a second apply later|bootstrap|
|D|Sort key `item_id` of the table `rl-ds-registry`. A later change replaces the table|`16-base`|
|E|Probe buckets with digits in their name, operator only (already in `bootstrap/rules.py`; say no to have it removed)|bootstrap|

Not needed for the first stack: prompts and temperature, the holdout, the plan tag, the `t_interval` result of the full
grid.

## 0. Accept the decision records

In `brief-16/docs/adr/0002-oidc-jobs.md` set the status to accepted. ADR 0001 can wait until the plan is tagged.

## 1. Commit

Tell the Brief 16 session. It commits `brief-16/`, `tools/`, `.github/` and `docs/site/` by explicit path, after a last
look of the security gate. The tests of Briefs 18 and 19 read `tools/` and `brief-16/contracts/`, so these must be in
the first push. Undo before the push: `git reset --soft HEAD~1` moves only the last commit, so ask the session first;
other sessions commit to the same branch.

## 2. The environments

On GitHub: Settings, Environments, New environment. The same for `ds`, `ds-release` and `ds-holdout`:

- Required reviewers: on, the owner is the only one.
- Prevent self-review: off. The owner starts the runs and is the only reviewer, so nobody else could approve.
- Allow administrators to bypass configured protection rules: **off**. GitHub turns it on by default.
- Deployment branches and tags: Selected branches and tags, one rule, the branch `main`.
- No environment secret and no variable.

Check. It only reads, and prints one line per environment or `MISSING`:

```bash
cd /mnt/c/pokusy/project52
for name in ds ds-release ds-holdout; do
  gh.exe api "repos/pdobesh/project52/environments/$name" --jq '[.name,
    "bypass=\(.can_admins_bypass)",
    "reviewers=\([.protection_rules[] | select(.type == "required_reviewers") | .reviewers[].reviewer.login] | join("+"))",
    "custom_branches=\(.deployment_branch_policy.custom_branch_policies)"] | join(" ")' || echo "MISSING $name"
  gh.exe api "repos/pdobesh/project52/environments/$name/deployment-branch-policies" \
    --jq '[.branch_policies[] | "\(.type) \(.name)"] | join(", ")'
done
```

Right for each one: `bypass=false reviewers=pdobesh custom_branches=true`, and below it `branch main`. Anything else:
stop and correct it. Undo: delete the environment on the same page.

## 3. Repository settings

On GitHub, Settings. Values from `docs/lab-settings.md`:

- Actions, General: allow GitHub-owned actions and `hashicorp/setup-terraform@*` only, require SHA pinning, require
  approval for all external contributors, default workflow token read-only, no approval of pull requests.
- General, Pull requests: rebase merging only.
- Code security: secret scanning and push protection stay on.
- The ruleset `main-protection` comes in step 8, because it rejects a direct push to `main`.

Undo: set the old value on the same page.

## 4. The secret

The command asks for the value, so it stays out of the shell history. Alone it opens nothing: no role trusts the
repository before step 7.

```bash
cd /mnt/c/pokusy/project52
gh.exe secret set ACCOUNT_ID --repo pdobesh/project52
gh.exe secret list --repo pdobesh/project52
```

Expected: one line `ACCOUNT_ID`. Undo: `gh.exe secret delete ACCOUNT_ID --repo pdobesh/project52`.

## 5. Push, CI and the claims

A push of `main` publishes the commits of every session. It cannot be taken back without rewriting history.

```bash
cd /mnt/c/pokusy/project52
git.exe push origin main
gh.exe run list --repo pdobesh/project52 --limit 5
```

Expected: `ci` passes (never run on GitHub so far; the job of Brief 19 was not run anywhere after the last changes).
`terraform` prints the claims of its token and **fails** in the plan jobs, because there is no role yet. No apply job
runs. Stop if an apply job waits for approval.

Print the other claims. Run these two only before the bootstrap; later the second one is a live run.

```bash
cd /mnt/c/pokusy/project52
gh.exe workflow run terraform.yml --ref main -f claims_only=true
gh.exe workflow run evals-live.yml --ref main -f brief=16 -f suite=probe
```

`claims_only` waits for your approval of `ds`; both runs fail after they printed. The claims of a pull request come with
the first pull request.

## 6. Probe, wave 1

Only reads, profile `tf-admin`. Commands and the meaning of "go": `runbook-probe.md`, "Prepare once" and "Wave 1".

## 7. Bootstrap

Before it: decisions C and E, everything committed and pushed, local `main` equal to `origin/main`, `tf-admin` signed
in. The OIDC provider of GitHub exists already (`projekt41` owns it).

```bash
cd /mnt/c/pokusy/project52
cp -n brief-16/bootstrap/backend.hcl.example      brief-16/bootstrap/backend.hcl
cp -n brief-16/bootstrap/terraform.tfvars.example brief-16/bootstrap/terraform.tfvars
notepad.exe brief-16/bootstrap/backend.hcl
notepad.exe brief-16/bootstrap/terraform.tfvars
```

In the first file replace `<ACCOUNT_ID>` and leave the key. In the second put the ARN of your own IAM user or role (never
`claude-ro`, no session ARN). Both files are ignored by Git.

```bash
.venv/Scripts/python.exe tools/apply.py bootstrap --profile tf-admin --plan-only
```

Expected without `brief-17`: **create 62, update 0, destroy 0** (12 roles with 4 resources each and 14 managed policies,
counted from the golden files, not from a plan). With `brief-17` merged the number is higher. IAM costs nothing. Stop on
any update or destroy, and if `terraform test` fails. If Terraform reports "timeout while waiting for plugin to start",
run it again (seen on this machine under load).

Then compare the printed claims of step 5 with the trust policies in `brief-16/bootstrap/tests/golden/`. When they agree,
set `trust_confirmed: true` in `brief-16/bootstrap/roles.yaml`, let a session commit it, push, and apply:

```bash
cd /mnt/c/pokusy/project52
git.exe push origin main
.venv/Scripts/python.exe tools/apply.py bootstrap --profile tf-admin
```

Read the plan, then answer `yes`. Undo: `brief-16/bootstrap/TEARDOWN.md`. Then run the check of step 2 again.

## 8. Ruleset

Create `main-protection` on the default branch: no deletion, no force push, pull request required with 0 approvals,
rebase only, required check `ci`, no bypass. From here on every change reaches `main` by a pull request, so each brief
needs its own branch and worktree. Undo: delete the ruleset.

## 9. Stack `16-base`

```bash
cd /mnt/c/pokusy/project52
gh.exe workflow run terraform.yml --ref main
```

Read the masked plan in the log of `plan-16-base`. Expected: **16 to create, 0 to change, 0 to destroy**, about
**0.30 USD a month** (an estimate from `brief-16/infra/16-base/README.md`; unit prices not looked up). A plan under
`claude-ro` could not be made beforehand: the AWS provider did not start on this machine. Approve `ds` for
`apply-16-base` only. Stop on any change or destroy. Undo: `brief-16/ops/README.md`, "Teardown".

**The same run then asks to apply every other stack folder on `main`.** Approve one at a time, and reject a stack until
its conditions hold:

|Stack|Approve only when|Cost, an estimate of its brief|
|---|---|---|
|`17-serve`|`16-base`, probe tests 1, 3, 4 and 5|about 0.6 USD for the whole brief, live calls included|
|`18-decide`|its certificate and policy exist (`brief-18/PLAN.md`, step 12), holdout window done|about 0.37 USD a month, without S3, DynamoDB and logs|
|`19-monitor`|bootstrap, `16-base`, both probe waves|about 0.5 USD for the whole brief|
|`20-sandbox`|frozen task set, `16-base`, its probe test 2 says "go", room for one more VPC|about 5 USD for the whole brief, cap 7|

The number of resources of these stacks is not known yet: they read `16-base` by name, so they cannot be planned before
it exists. The masked plan of the workflow shows it before you approve.

## 10. Probe, wave 2

First create the profile in `~/.aws/config` on Windows. A session never touches that file.

```ini
[profile rl-ds-operator]
role_arn = arn:aws:iam::<ACCOUNT_ID>:role/rl/ds/rl-ds-operator
source_profile = tf-admin
region = eu-north-1
```

Then `runbook-probe.md`, "Wave 2". Test `p5-lambda-package` of Brief 19 needs its package built and uploaded first
(`brief-19/handover/README.md`, step 9, "Build and upload"); without it the test ends in `error` with `NoSuchKey`.
Without `rl-ds-fn-probe` tests 1, 3 and 5 fail or are left out with `--test`.

## Not ready yet

- `holdout-score.yml` and `drift-drills.yml` are handed over in the `handover/` folders of Briefs 18 and 19 and are not
  installed.
- `sandbox-drills.yml` is not installed.
- The live runs of Brief 16 did not need the holdout: they needed the two hashes of the analysis plan and the tag
  `plan-b16-v1`.
