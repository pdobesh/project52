# Lab settings for Briefs 16 to 20

Approved by the owner on 2026-12-24. Derived from `project51/docs/lab-settings.md`. Names come from
`ds-interfaces-v1.md`; if a name here differs, the interfaces file wins. For every other setting this
file wins over a plan; a brief that needs something else asks the owner and records it in its ADR.

## AWS

| Setting | Value |
|---|---|
| Account | the lab account, AWS Free plan |
| Region | `eu-north-1` only; the account's SCP allows no other. No cross-Region inference profile |
| Tags on every resource that takes them | `Project = aws-reliability-lab`, `Repo = project52`, `ManagedBy = <root module>` |
| Claude's identity | `claude-ro` (profile `default`, read-only): checks and `terraform plan -lock=false`. Which identity a profile has is read with `aws sts get-caller-identity`, without printing the account ID; never with `aws configure` |
| Owner only | every `terraform apply` and `destroy`, `tools/apply.py`, probes, admin and operator profiles, `~/.aws/config`, the console |
| Account ID | never in Git, also inside an ARN, a bucket name, plan output or an error message. Templates use `${account_id}`; tests use `<ACCT>` |
| Bucket names | `<name>-<account>-<region>`; public access blocked, `BucketOwnerEnforced`, `force_destroy = false` |
| Roles | prefix `rl-ds-`, path `/rl/ds/`. One policy template per role (`policies/<role>.json.tftpl`) with a golden file; session at most 3600 s, except `rl-ds-ci-eval` with 21600 s (owner's decision of 2026-12-24: a queue job runs up to 300 minutes); exclusive inline policies and attachments. In `rl-ds-ci-apply` and `rl-ds-ci-plan` the base with every Deny stays inline and each brief's part is a managed policy of its own, because one role holds at most 10,240 characters of inline policy |

## Terraform

| Setting | Value |
|---|---|
| Terraform | `1.17.0` in `.terraform-version`, `required_version = "~> 1.17"` |
| AWS provider | `>= 6.75.0, < 7.0.0`, locked at `6.75.0`; `.terraform.lock.hcl` is committed |
| Backend | `backend "s3" {}`, values from the gitignored `backend.hcl` (commit only `backend.hcl.example`) |
| State bucket | `tfstate-<ACCOUNT_ID>-eu-north-1`, `encrypt = true`, `use_lockfile = true` |
| State key | `project52/brief-NN/<root>/terraform.tfstate` |
| Credentials | from the environment, never in a `.tf` file |
| Checks after every change | `fmt -check -recursive`, `init -backend=false -lockfile=readonly`, `validate`, `test` with a mocked provider and golden files |

## GitHub repository

The owner sets these for `project52`. Their present state was not checked for this draft.

| Setting | Value |
|---|---|
| Visibility | public |
| Ruleset `main-protection` on the default branch, no bypass | no deletion, no force push, pull request required (0 approvals), rebase only, required check. Created after the first push, because it would reject a direct push to `main` |
| Merge methods | rebase only, with `gh pr merge --rebase` on the owner's word. After every merge the session checks the author and committer e-mail of each new commit: only GitHub noreply addresses. It reports a wrong one by commit hash, never by the address |
| Actions | GitHub-owned actions and `hashicorp/setup-terraform@*` only, SHA pinning required |
| Default workflow token | read, cannot approve pull requests |
| Secret scanning and push protection | on |

The required check is the summary job `ci` of the shared `ci.yml` (Brief 16). A required check never has
a path filter, a matrix or a changed name.

## GitHub Actions

- `runs-on: ubuntu-24.04`, a `timeout-minutes` on every job, `permissions: contents: read` at the top,
  `persist-credentials: false` on checkout.
- Actions pinned by commit SHA:
  - `actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1` (v7.0.1)
  - `actions/setup-python@6d4fd22b20465ccc0f7354476588e8df7c9ca0e0` (v7.1.0)
  - `hashicorp/setup-terraform@dfe3c3f87815947d99a8997f908cb6525fc44e9e` (v4.0.1)
  - `actions/attest@1e69f48acb82d1966a394da916b4c1698aa569d6` (v4.2.2), only for `model-release.yml` (Brief 17)
- Python 3.12 from `.python-version`; `pip install --require-hashes --no-deps -r <requirements>.txt`.
- `concurrency` on every workflow. A run on `main` and a job that writes state are never cancelled.
- **Required checks have no AWS access:** no `id-token: write`, no secrets, no `AWS_*` variables, no
  `boto3`; the job fails if it finds one.

### Jobs that need AWS

The IAM OIDC provider `token.actions.githubusercontent.com` exists in the account (checked in
`project51` on 2026-12-23). `projekt41` owns it: read it as a data source, never create, change or
delete it.

- No stored AWS key, ever. The only repository secret is `ACCOUNT_ID`, an identifier that GitHub masks.
- `id-token: write` only on the job that needs it, and only where an accepted ADR names that job.
- Roles are assumed with `tools/oidc_env.sh`, not with a third-party action.
- Trust uses `StringEquals` only, one statement per subject, `aud = sts.amazonaws.com`, and the subject
  with numeric IDs, prefix `repo:pdobesh@354404008/project52@1509984513:`. The ID of
  `project51` must not be reused.

| Statement | `sub` suffix | Also pinned |
|---|---|---|
| Pull request | `pull_request` | `workflow` |
| `main` | `ref:refs/heads/main` | `job_workflow_ref` (file at `refs/heads/main`) |
| Environment | `environment:ds`, `environment:ds-release` or `environment:ds-holdout` | `job_workflow_ref`, `ref = refs/heads/main` |

- Which role uses which subject and workflow file: `ds-interfaces-v1.md`, section 3.
- Environments: the owner is the required reviewer, `main` is the only branch, no admin bypass. The
  owner creates all three by hand before the first run that names them.
- Plan runs on pull requests of this repository (not forks) and on `main`; the comment is masked.
  Apply uses the saved plan after its SHA-256 is compared.

## Commands for the owner

Taken over from `project50`. For every command that the owner is asked to run: in a plan, a README, a
runbook, a hand-over and in the conversation with a session.

- WSL bash. No PowerShell and no `cmd` syntax. The block is marked `bash`; a long command goes on with
  a backslash.
- Start at the root of the checkout: `cd /mnt/c/pokusy/project52`. Paths are `/mnt/c/...`.
- Windows tools with `.exe`: `aws.exe`, `terraform.exe`, `gh.exe`. Tools that are installed only in WSL
  (`gitleaks`, `pre-commit`, `tflint`, `trivy`, in `~/.local/bin`) without it.
- A profile for one command only, never with `export`:

  ```bash
  WSLENV=AWS_PROFILE AWS_PROFILE=<profile> terraform.exe -chdir=<root> init -backend-config=backend.hcl
  ```

- Profiles: `tf-admin` for the bootstrap, the first wave of the probe and the manual test 2;
  `rl-ds-operator` for the second wave and the manual steps. The owner creates the second one in
  `~/.aws/config` after the bootstrap, when the role exists. There is no local profile for applying a
  stack: `terraform.yml` does that.
- Python: a tool that writes hashed files (generators, holdout, full grid) runs with Python in WSL. A tool
  that calls AWS under the owner's profile (`probe_ds.py`, `apply.py`, `pull_results.py`) runs with
  `python.exe` of the Windows `.venv` (`.venv/Scripts/python.exe`), because the sign-in is on Windows; it
  writes LF line endings.
- Output that is saved or passed on holds no account ID, also inside an ARN or an error message.

## Security gate

As in `CLAUDE.md`, which wins if the two differ.

- The `public-repo-security` subagent runs:
  - before every push, the first one included, on the commits being pushed and the working tree;
  - before a commit that touches `.github/workflows/`, `.claude/`, `.gitignore`, `CLAUDE.md` or docs
    with commands, or in a brief `bootstrap/`, `infra/`, `handover/`, `evals/`, `sandbox/`, policies,
    recordings, transcripts, fixtures or results, and code that the owner runs with a stronger profile
    (`tools/`, `ops/`, `probe.yaml`);
  - after a change of the repository settings.
- BLOCK stops the commit and the push; WARN needs the owner's agreement. If the agent file is missing,
  the gate has not passed.
- `.pre-commit-config.yaml` runs gitleaks with `.gitleaks.toml` on the staged changes. Only the owner runs
  `pre-commit install`, in WSL, and only when every session commits from WSL: under `git.exe` the hook
  does not find `pre-commit`, and the commit is refused. Until then the gate runs gitleaks with the same
  file.
- Never in Git: keys, tokens, passwords, private keys, state, plan files, `*.tfvars` (except
  `*.example`), `backend.hcl`, an account ID, a personal e-mail address, an absolute path with the
  Windows user name, holdout labels or the holdout seed, third-party data.
- Commits use the GitHub noreply address. Check the local git config before the first commit.

## Open

- **Shared checkout.** As in `project51`: after the first push and before the ruleset is created, each
  brief gets its own branch and git worktree.
- **Lambda runtime.** Python 3.12, x86_64, for every function. An exception needs an ADR.
- **Day-0 probes** of `reference-ds-stack.md` have not run on the account.
