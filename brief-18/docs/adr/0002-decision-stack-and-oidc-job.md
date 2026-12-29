# ADR 0002: The stack `18-decide` and the one job with `id-token: write`

- Status: **accepted**.
- Accepted by, date: the owner, 2026-12-29.

## Context

`docs/lab-settings.md` allows `id-token: write` only on a job that an accepted decision record names. The stack also
needs some names and choices that `ds-interfaces-v1.md` does not have.

## Decision

**1. The job.** In Brief 18 exactly one job may ask for an ID token:

| Workflow | Job | Environment | Role | Why |
|---|---|---|---|---|
| `.github/workflows/holdout-score.yml` | `score` | `ds-holdout` | `rl-ds-ci-holdout` | read the sealed labels once and write counts |

The same job prints the claims of its token in the mode that assumes no role. No other job, workflow or function may
read the labels. Plan and apply of the stack use the jobs of `terraform.yml` (ADR 0002 of Brief 16).

**2. The seal.** The bucket policy denies reads of objects to every principal except `rl-ds-ci-holdout`, and writes to
every principal except `rl-ds-operator`. Apart from requests without TLS, it denies no bucket action and no delete, so the plan role reads the
configuration and the owner can always empty and remove the bucket. The limit: whoever may change the policy, which
includes `rl-ds-ci-apply` after an approval, can lift the seal. It guards against mistakes, not against an administrator.

**3. The read counter** `rl-ds-holdout-reads` has the key `artefact_sha256`. The policy is an attribute, so a second
policy for the same artefact is refused too.

**4. Names outside the interfaces** (proposals, open question 9): the metric `AuditCusum` in `RL/DS` without dimensions;
the keys `run_id` and `task_id` of `rl-ds-escalations`; the state `audit/<run_id>/state-<NNNN>.json`.

**5. The metric is a log line** in the embedded metric format. `cloudwatch:PutMetricData` cannot be limited to a
resource name, so the role does not get it.

**6. A rule every minute, not a scheduler or an S3 event.** EventBridge rules are on the MUST list; a trigger on the
shared bucket `rl-ds-runs` is not allowed. A run polls for 45 of the 60 seconds while a stream is open.

**7. No dependencies in the packages.** Both functions use the standard library and the `boto3` of the Lambda runtime.
We do not pin that version. The functions call a few plain operations of S3, SSM and DynamoDB; `boto3` in the zip would
need a lock file and a download in every build job.

**8. The owner destroys the stack locally.** There is no way to do it in CI: `rl-ds-ci-apply` may not delete the tables
or the holdout bucket, and that stays so. Before it, the holdout score is in `brief-18/results/` and the owner has
deleted every object version in the holdout bucket, because `force_destroy` is `false`. In WSL bash, from the root of the
checkout, with a filled `backend.hcl` (not run yet):

```bash
WSLENV=AWS_PROFILE AWS_PROFILE=<profile> terraform.exe -chdir=brief-18/infra/18-decide init -lockfile=readonly -backend-config=backend.hcl
# A destroy reads no package, but the variable is required: any key of the right form will do.
key="packages/18-decide/$(printf '0%.0s' {1..64}).zip"
WSLENV=AWS_PROFILE AWS_PROFILE=<profile> terraform.exe -chdir=brief-18/infra/18-decide destroy \
  -var="package_keys={\"rl-ds-audit\":\"$key\",\"rl-ds-decide\":\"$key\"}"
```

## Rejected

- A destroy job in `terraform.yml`: the CI role would need the right to delete the read counter and the sealed labels.

- `s3:*` or `s3:Get*` in a Deny for principals: it would lock the plan role and the owner out of the bucket.
- The label object as a Terraform resource: Terraform would read it and keep its hash in the state.
- A second alarm on errors of `rl-ds-audit`: Brief 18 has one alarm. The replay stops when a stream is not opened or
  not finished in time, so a silent audit does not look like a clean chart.
- `certified` as the first value of the mode: a new stack would automate before the first audit.

## Later decision: two applies of `18-decide`

Decided by the owner on 2026-12-29, passed to this session by the coordinator session: the stack is applied first with
the placeholder policy, which escalates everything, and a second time after the certificate. This departs from the
condition of step 9 of the first-push runbook (certificate and policy exist). Each apply still needs the owner's
approval of its plan summary and cost.
