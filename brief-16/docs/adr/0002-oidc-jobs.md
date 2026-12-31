# ADR 0002: jobs that may ask GitHub for an ID token

Status: accepted by the owner on 2026-12-25, with the known limit on build steps below.
Date: 2026-12-24

## Context

A job with `id-token: write` can ask for a token, and with the token it can assume a role in the AWS account.
`docs/lab-settings.md` allows the permission only on a job that needs it and that an accepted ADR names. The
repository is public and all briefs share it, so one careless workflow would lend a role to every pull request.

## Decision

Only these jobs have `id-token: write`. Every one of them sets it on the job; the workflow itself has
`contents: read`.

|Workflow|Job|Role|Subject|Why it needs AWS|
|---|---|---|---|---|
|`terraform.yml`|`plan-16-base`|`rl-ds-ci-plan`|`pull_request`; `ref:refs/heads/main`|reads the state and the resources, keeps the saved plan|
|`terraform.yml`|`plan-17-serve`|`rl-ds-ci-plan`|the same|the same|
|`terraform.yml`|`plan-18-decide`|`rl-ds-ci-plan`|the same|the same|
|`terraform.yml`|`plan-19-monitor`|`rl-ds-ci-plan`|the same|the same|
|`terraform.yml`|`plan-20-sandbox`|`rl-ds-ci-plan`|the same|the same|
|`terraform.yml`|`apply-16-base`|`rl-ds-ci-apply`|`environment:ds`|uploads packages, applies the saved plan|
|`terraform.yml`|`apply-17-serve`|`rl-ds-ci-apply`|the same|the same|
|`terraform.yml`|`apply-18-decide`|`rl-ds-ci-apply`|the same|the same|
|`terraform.yml`|`apply-19-monitor`|`rl-ds-ci-apply`|the same|the same|
|`terraform.yml`|`apply-20-sandbox`|`rl-ds-ci-apply`|the same|the same|
|`terraform.yml`|`claims-ds`|`rl-ds-ci-apply`|`environment:ds`|prints the claims of a token of the environment `ds`, started by hand; changes nothing|
|`terraform.yml`|`destroy-plan-20-sandbox`|`rl-ds-ci-plan`|`ref:refs/heads/main`|plans the removal of the stack `20-sandbox` and keeps the plan, started by hand only|
|`terraform.yml`|`destroy-20-sandbox`|`rl-ds-ci-apply`|`environment:ds`|removes what that saved plan names, after the approval; no other stack|
|`terraform.yml`|`destroy-plan-17-serve`|`rl-ds-ci-plan`|`ref:refs/heads/main`|the same for the stack `17-serve`|
|`terraform.yml`|`destroy-17-serve`|`rl-ds-ci-apply`|`environment:ds`|the same for the stack `17-serve`|
|`terraform.yml`|`destroy-plan-19-monitor`|`rl-ds-ci-plan`|`ref:refs/heads/main`|the same for the stack `19-monitor`|
|`terraform.yml`|`destroy-19-monitor`|`rl-ds-ci-apply`|`environment:ds`|the same for the stack `19-monitor`|
|`terraform.yml`|`denied-read-18`|`rl-ds-ci-apply`|`environment:ds`|tries to read one byte of the holdout labels and expects the refusal of the bucket policy, started by hand only; changes nothing|
|`evals-live.yml`|`evals-live`|`rl-ds-ci-eval`|`ref:refs/heads/main`|calls Nova Lite, holds the lease, counts the budget, writes `runs/`|
|`model-release.yml`|`train`|`rl-ds-ci-train`|`ref:refs/heads/main`|writes snapshots, models and version items, started by hand only|
|`model-release.yml`|`release`|`rl-ds-ci-release`|`environment:ds-release`|publishes a version and moves the alias, after the approval|
|`drift-drills.yml`|`drill`|`rl-ds-ci-drill`|`ref:refs/heads/main`|writes the rows of one drill and reads what the monitor did, started by hand only|
|`sandbox-drills.yml`|`live`|`rl-ds-ci-sandbox`|`ref:refs/heads/main`|runs the sandbox drills through `rl-ds-analyst` and writes `sandbox-drills/`, started by hand only|
|`holdout-score.yml`|`score`|`rl-ds-ci-holdout`|`environment:ds-holdout`|reads the holdout labels once per artefact, scores and writes the counted result, after the approval|

Rules that go with the table:

- `ci.yml` has no such job, the optional job `heavy` included. It has no secret, no `AWS_*` variable and no `boto3`.
- One role is assumed from one workflow file only, with `tools/oidc_env.sh`. The trust policy pins the file, the
  subject and the audience with `StringEquals`.
- `build` and `comment` of `terraform.yml` have no token. A build runs code of packages, and the comment job has
  `pull-requests: write`; neither is combined with a role.
- A pull request from a fork gets no role. No workflow uses `pull_request_target`, and none of these files may offer
  `workflow_call`.
- The apply jobs, `destroy-17-serve`, `destroy-19-monitor`, `destroy-20-sandbox` and `claims-ds` run in the environment `ds`: the owner approves, only `main`, no admin bypass.

The two rows of `model-release.yml` (17) were accepted by the owner on 2026-12-26.

The jobs of `drift-drills.yml` (19) and `sandbox-drills.yml` (20) were accepted by the owner in ADR 0002 of Brief 19
(2026-12-26) and ADR 0001 of Brief 20 (2026-12-27). `holdout-score.yml` (18)
is not in the table yet: the owner accepts its row before the workflow reaches `main`.

The guard `permissions` in `brief-16/ci/guards.py` reads the table above and fails on a job with `id-token: write`
that is not in it. The required check therefore goes red when a workflow and this ADR differ. It does not read the
status of the ADR: that the owner has accepted it stays a manual check.

## Alternatives

- **`id-token: write` for a whole workflow.** Shorter, but the build and the comment job would get it too.
- **A list inside the guard.** The list could change without a decision being written down.
- **Stored AWS keys.** Ruled out by `docs/lab-settings.md`.

## Consequences

- A new job with a role needs a change of this file, so a review sees it.
- `claims-ds` can assume `rl-ds-ci-apply` after an approval, although it only prints claims. After the bootstrap it
  has no further use; the owner may ask for its removal then.

## Known limit: build scripts run in jobs that may ask for a token

The plan, apply and destroy jobs of `terraform.yml` rebuild the packages (`ops/packages.py build`, which calls
`brief-NN/tools/build_package.sh`) before they assume their role. Every step of a job with `id-token: write` can
ask GitHub for a token of that job, so a build script or a dependency it installs could assume the role. The
build runs only for code of this repository (no forks), with hash-locked dependencies, after review on `main`.
The full fix is to build in a job without `id-token` and pass the package on, which needs a pinned artifact
action that the lab settings do not list. Open, for the owner.

