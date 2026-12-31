# Operations of Brief 16

| File | Used by |
|---|---|
| `stack.sh`, `packages.py`, `plan_store.py`, `plan_comment.py` | `.github/workflows/terraform.yml`, never by hand |
| `packages.py zip <folder> <file.zip>` | the `build_package.sh` of every brief: the same content gives the same bytes |
| `teardown.py` | the owner, below |

## Packages of a stack

`brief-NN/tools/build_package.sh <out_dir>` writes one or more zips named in lower case (`rl-ds-model.zip`). It gets a
clean environment (no token, no `AWS_*`) and runs from `brief-NN/`. The stack declares what it takes (a proposal of
Brief 16, not in the interfaces yet). Several zips:

```hcl
variable "package_keys" {
  description = "Package name without .zip => object key in rl-ds-registry"
  type        = map(string)
}
```

`terraform.yml` fills it with `packages/<stack>/<sha256>.zip`. A stack with exactly one zip may instead declare
`variable "package_sha256"` (string) and build that key itself. Only a stack with packages may also declare
`variable "plan_sha256"`: it gets the SHA-256 of `brief-NN/plan/analysis-plan-v1.yaml`, which therefore has to be kept
in canonical form.

## What is left in AWS

Read only. The exit code is 0 when nothing is left, 3 when something is, 2 when a check could not run: then the answer
is unknown, not zero. No account ID is printed.

```bash
cd /mnt/c/pokusy/project52
WSLENV=AWS_PROFILE AWS_PROFILE=tf-admin python3 brief-16/ops/teardown.py
```

It looks for log groups, alarms, anomaly models, parameters, buckets, object versions, unfinished uploads, tables,
functions, event rules, schedules, networks, roles, policies and stored plans. It does not see custom metrics (they
expire by themselves), SageMaker model packages, or anything named outside `rl-ds-` and `/rl/ds/`.

## Destroy `20-sandbox`, `19-monitor` or `17-serve`, only by the owner

`terraform.yml` can remove these three stacks. The bootstrap, `16-base` and the other stacks cannot be chosen.
`19-monitor` is retired in `stack.sh`: ordinary runs no longer plan it. For it, run the steps below with
`19-monitor` in the input and the job names (results of Brief 19 in Git, `/rl/ds/monitor/enabled` is `false`,
`brief-19/tools/teardown.sh before` passes).
`17-serve` is retired too: its folder and offline checks stay, and it is destroyed only after the results of
Brief 17 are on `main`. The item `alias#live` and the buckets belong to `16-base` and stay.

1. The results of Brief 20 are in Git, and `/rl/ds/agent/enabled` is `false`.
2. On GitHub: Actions, `terraform`, Run workflow, branch `main`, `destroy_stack` = `20-sandbox`. Or in WSL:

   ```bash
   cd /mnt/c/pokusy/project52
   gh.exe workflow run terraform.yml --ref main -f destroy_stack=20-sandbox
   ```

3. Read the masked plan in the log of `destroy-plan-20-sandbox`. The last line must say 0 to add and 0 to change.
4. Approve the environment `ds`. `destroy-20-sandbox` compares the SHA-256 of the plan and applies exactly that plan.
   It cannot be undone. If the stack changed since the plan, Terraform refuses it: start again. To stop, reject.
   Lambda may need 20 minutes for its network interfaces.
5. Run the leftover check above.

`20-sandbox` is retired in `stack.sh` as well: no later run plans it, although `brief-20/infra/20-sandbox/` stays in Git.

`18-decide` is retired too, but it cannot be chosen here. The owner removes it by hand, as `brief-18/docs/runbook.md`,
part C, says. A retired stack gets no more changes from `terraform.yml`, also while it is still up.

## Teardown, only by the owner

Before the account closes on 9 May 2027. Everything here is final.

Planned for April 2027 (`DECISIONS.md`). If the owner's computer cannot reach AWS, do it in AWS CloudShell, signed in to
the console with the owner's admin role, never as root. Start from a new clone, because CloudShell deletes a home folder that was not used for 120 days:

```bash
git clone https://github.com/pdobesh/project52.git ~/p52-teardown && cd ~/p52-teardown
export AWS_CLI=aws TF_DATA_DIR=/tmp/tf-16-base   # the home folder holds 1 GB, too little for the provider
```

Then run the commands below without `WSLENV=AWS_PROFILE AWS_PROFILE=tf-admin` and without `cd /mnt/c/pokusy/project52`,
with `terraform` for `terraform.exe` and `aws` for `aws.exe`. Terraform has the version in `.terraform-version`, with its
published SHA-256 checked. For the bootstrap set `TF_DATA_DIR=/tmp/tf-bootstrap`, and write its `backend.hcl` and
`terraform.tfvars` (with `owner_operator_arns`) from the examples: the clone has neither. These files hold the account ID,
so never commit them, and at the end remove the clone: `rm -rf ~/p52-teardown`.

1. Every result from `rl-ds-runs` is in Git and its SHA-256 matches. The site is built and merged.
2. The other stacks are gone, by the teardown of their brief: `19-monitor` and `20-sandbox` at any time after their
   drills, `17-serve` and `18-decide` in any order: `rl-ds-decide` does not call the functions of `17-serve`.
3. See what is in the two buckets. This only counts:

   ```bash
   cd /mnt/c/pokusy/project52
   WSLENV=AWS_PROFILE AWS_PROFILE=tf-admin python3 brief-16/ops/teardown.py empty --bucket runs
   WSLENV=AWS_PROFILE AWS_PROFILE=tf-admin python3 brief-16/ops/teardown.py empty --bucket registry
   ```

4. Delete every version. **It cannot be undone.** The flag repeats the name of the bucket:

   ```bash
   WSLENV=AWS_PROFILE AWS_PROFILE=tf-admin python3 brief-16/ops/teardown.py \
     empty --bucket runs --delete-all-versions-of runs
   WSLENV=AWS_PROFILE AWS_PROFILE=tf-admin python3 brief-16/ops/teardown.py \
     empty --bucket registry --delete-all-versions-of registry
   ```

5. Remove the stack. `backend.hcl` comes from `backend.hcl.example`. Read the plan before the second command:
   16 to destroy, nothing else.

   ```bash
   WSLENV=AWS_PROFILE AWS_PROFILE=tf-admin terraform.exe -chdir=brief-16/infra/16-base \
     init -backend-config=backend.hcl -lockfile=readonly
   WSLENV=AWS_PROFILE AWS_PROFILE=tf-admin terraform.exe -chdir=brief-16/infra/16-base \
     plan -destroy -out=tfplan
   WSLENV=AWS_PROFILE AWS_PROFILE=tf-admin terraform.exe -chdir=brief-16/infra/16-base apply tfplan
   rm brief-16/infra/16-base/tfplan
   ```

6. Look for leftovers with the first command of this file. Log groups that Lambda made stay after a destroy. Delete
   each one that is listed:

   ```bash
   WSLENV=AWS_PROFILE AWS_PROFILE=tf-admin aws.exe logs delete-log-group --region eu-north-1 \
     --log-group-name <name from the list>
   ```

7. The bootstrap comes last: Lambda needs the role of Brief 20 until its network interfaces are gone. Then run the
   leftover check once more. It ends with 0.
