# project52

Briefs 16 to 20 of the lab series (Briefs 11 to 15 are `project51`): evaluation science, model release
path, selective automation, drift drills, analysis agent in a sandbox. One shared repository, one folder
and one Claude Code session per brief.

The repository is **public**. Every pushed commit is published and stays in history.

## Where to look

- Assignment and plan: `brief-NN/BRIEF.md` (kept unchanged), `brief-NN/PLAN.md`.
- Shared files: `docs/lab-settings.md` (settings), `ds-interfaces-v1.md` (names, schemas, hand-ins),
  `reference-ds-stack.md` (versions, limits, probes). Where a plan differs, they win. A brief that needs
  something else asks the owner and records it in its ADR.
- A name or field that is only in a draft or a plan is a proposal until the owner approves it.
- A brief starts from the schemas and its own stub. It never waits for another brief's live system.

## Shared checkout

All sessions work in one checkout on `main` and share one Git index.

- Edit, stage and commit only paths under your own `brief-NN/`, except as "Shared files" says. Never
  `git add -A` or `git commit -a`.
- A session may commit its own folder without asking, except files under the security gate. Commit by
  explicit path (`git commit -m "..." -- <paths>`), so that files another session staged stay out.
- Do not switch branches, stash, reset, rebase or clean. Rewriting history is the owner's decision.
- To change something in another brief's folder, ask that brief's session or the owner.
- Commits use the GitHub noreply address from the local Git config. Do not change it.
- **Nobody pushes without the owner's word.** A push of `main` publishes the commits of all sessions.
- After the first push and before the ruleset, every brief gets its own branch and worktree. Changes then
  reach `main` only by pull request, merged by rebase on the owner's word.
- The first push also waits for the masking check (account ID, ARNs, e-mail addresses) and until no
  commit carries a personal e-mail address. Never print that address, not even in a report.

## Shared files

Brief 16 writes `ci.yml`, `terraform.yml` and `evals-live.yml`; `brief-16/bootstrap/`, the only bootstrap
for roles under `/rl/ds/`; the probe `brief-16/tools/probe_ds.py`; `brief-16/contracts/`; the packages
`labsim` (core) and `evalstats`; the results site; every root file,
`tools/`, `.claude/` and `docs/`.

A workflow only one brief uses belongs to that brief, which tells Brief 16: `model-release.yml` (17),
`holdout-score.yml` (18), `drift-drills.yml` (19), `sandbox-drills.yml` (20). A role is assumed from one
workflow file only. Every change of a file outside the `brief-NN/` folders needs the owner's approval
first.

Other briefs hand in parts from their own folder, as `ds-interfaces-v1.md` says: `ci/offline.sh` (no
AWS, `boto3`, secrets or `AWS_*` variables), `bootstrap/roles.yaml`, `bootstrap/policies/`,
`infra/<stack>/`, `evals/run_live.sh`, `handover/`, `results/`, `probe.yaml`, `validation/claims.yaml`.
A part that extends a Brief 16 role holds Allow statements only, exact resource names, never `rl-ds-*`,
no `iam:PassRole`. A deployment step, resource name or template variable is a message to the Brief 16
session.

## Only the owner does this

- **AWS:** `terraform apply` and `destroy`, changes to state, `tools/apply.py`, the probe, loading or
  emptying buckets, every live model call, live drills, live evaluations, holdout scoring, every admin,
  apply or operator profile, `~/.aws/config`, the console.
- **GitHub:** repository settings, rulesets, environments, secrets, variables, approving a deployment,
  starting a workflow by hand, releases, the tag of an analysis plan.
- **Any step a plan lists as the owner's**, also when no permission rule names it.

`.claude/settings.json` denies many of these commands and asks before every `git push`. Never work
around a denial with another tool, shell or spelling: tell the owner, and propose a narrower pattern to
the Brief 16 session.

Write commands for the owner for WSL bash: Windows tools with `.exe`, `/mnt/c/...` paths, a profile for
one command only (`WSLENV=AWS_PROFILE AWS_PROFILE=<profile> terraform.exe ...`), never with `export`.

## Claude on AWS

- Claude's identity is `claude-ro` (profile `default`, read-only), for checks and for
  `terraform plan -lock=false`. Never use another profile or assume a role.
- After every Terraform change: `fmt -check -recursive`, `init -backend=false -lockfile=readonly`,
  `validate`, `test`. Before an apply, give the owner a summary of the plan (created, changed,
  destroyed) and an estimate of the monthly cost.
- Never read AWS credentials or the SSO and CLI caches, never print credential variables, never edit
  anything under `~/.aws/`.

## Live model calls and services

- Every live model call goes through `evals-live.yml` (one lease, at most 8 calls per minute, resume
  after a stop). The owner starts it, never beside the queue of `project51`.
- Call caps, smoke calls included: Brief 16: 2,000; Brief 17: 1,800; Brief 18: 2,000; Brief 19: 0;
  Brief 20: 3,600. Every agent loop has a step cap in code.
- MUST paths use only S3, DynamoDB, SSM, Lambda (zip), EventBridge, CloudWatch, Step Functions, Bedrock
  with `amazon.nova-lite-v1:0` in `eu-north-1`, GitHub Actions with OIDC and artifact attestations;
  Brief 20 adds a VPC without routes.
- Behind a probe, SHOULD or OPTIONAL only: AWS Signer, CodeDeploy, SageMaker Model Registry, Serverless
  Inference, MLflow App, AgentCore Code Interpreter and Evaluations, other in-Region models, AppConfig.
  A Pages workflow or Quarto needs an ADR.
- Out: cross-Region inference, SageMaker training, anything billed by the hour; a required check fails
  on it.

## Never in Git

- AWS keys, tokens, passwords, private keys.
- Terraform state, plan files, `*.tfvars` (except `*.example`), `backend.hcl`.
- An AWS account ID, also inside an ARN, a bucket name, plan output or an error message. Templates use
  `${account_id}`, tests use `<ACCT>`. Mask evidence before you save it.
- A personal e-mail address, or an absolute path with the Windows user name.
- Holdout labels and the holdout seed. Git holds only their hash.
- Third-party data. A job that is not a required check downloads it at a pinned commit with a checksum;
  `DATA-LICENCES.md` records licences and banned sources.

## Security gate

The subagent `public-repo-security` (`.claude/agents/public-repo-security.md`, adapted from
`project51`) runs:

- before every push, on the commits being pushed and the working tree;
- before a commit that touches `.github/workflows/`, `.claude/`, `.gitignore`, this file or docs with
  commands, or in a brief `bootstrap/`, `infra/`, `handover/`, `evals/`, `sandbox/`, policies,
  recordings, transcripts, fixtures or results, and code that the owner runs with a stronger profile
  (`tools/`, `ops/`, `probe.yaml`);
- after a change of the GitHub repository settings.

BLOCK: do not commit or push; tell the owner every finding and propose the fix. WARN: tell the owner and
go on only with the owner's agreement. PASS: say so in one line. If a secret is already on GitHub, it is
revoked or rotated first. If the agent file is missing, the gate has not passed: ask the owner.

## Models and the sandbox

- Models are ONNX or JSON; a required check fails on a pickle file or import. A model is loaded only
  when its digest equals the manifest; otherwise the rules answer.
- Code written by a model runs only in the executor of Brief 20: no credentials, no network, no install
  at run time. Its output is untrusted text. Never run it in a session or in a job with an AWS role.
- No system under test can read labels, `dgp.yaml`, a drill manifest or the holdout. Nothing it reads
  (key, file name, ID, prompt) names the expected label, fault class or trap. Each `ci/offline.sh` has a
  leak test.
- The holdout is read once per artefact, through `holdout-score.yml`; every read is counted.
- A switch is an SSM parameter: not `true` or unreadable means off.

## Measurement

- The unit is the task, question, stream or drill run, never the trial; a test fails on an interval over
  pooled trials.
- Before a live run the plan is fixed, hashed and tagged: estimand, unit, test and its sides, stopping
  rule, detectable difference, call cap. Every result row carries the plan hash; a later change is a
  logged deviation.
- Controls: a baseline without a model beside every model or agent, a method that must fail, a positive
  control for every zero. No judge model in a gate or required check.
- Results are `sim`, `measured` or `real`: never pooled, the source named in every table.
- Every statistic in a README comes from a committed script.

## Wording

- A simulation "estimates" or "shows", never "proves". A plan is "pre-specified, hashed and tagged",
  never "pre-registered". A bound is "certified under the stated assumptions on this data".
- A canary works on "replayed requests", never "traffic", "users" or "production".
- Never "compliant" or "validated". The pack is a "validation-style evidence pack modelled on draft EU
  GMP Annex 22 and the FDA draft framework; no regulated use; synthetic data".
- A difference smaller than the stated detectable difference is not interpreted.

## Data and evidence

- Committed data is synthetic (`synthetic = true`) or comes from the lab's public repositories at a
  pinned commit. No secret, personal data or public IP address.
- Report counts ("31 of 40") with an exact interval, never a bare percentage.
- Result files hold no prompt or response text: only counts, names, status, times, cost and hashes.
- Never publish the credit balance of the account, only the end date of the Free plan.
- Results, recordings and evidence are written by the tool that measured them. Never edit them by hand;
  run again instead. A failed run or a false alarm stays in the table.
- Say what was not run or not verified. An acceptance check without evidence is "not met".

## What every brief delivers

- README order: problem; decision; metric and plan before the score; baseline; counts with
  intervals; cost; failures; what it does not show; one run command; AI assistance.
- `brief-NN/DECISIONS.md`: what the coding agent wrote, what the owner reviewed or changed, alternatives
  rejected.
- `brief-NN/TALK.md`: title, abstract of at most 100 words, three figures, one failure, venue, deadline.
- `brief-NN/validation/claims.yaml`: requirement, risk, test, evidence path.

## Conventions

- Repository files are in English. Plans may be in Czech.
- LF line endings. Run generators and data tools in WSL: with CRLF the hashes differ.
- Python 3.12 on x86_64 for CI, tools and Lambda functions; dependencies pinned with hashes
  (`pip install --require-hashes --no-deps`).
- ADRs live in `brief-NN/docs/adr/`.
