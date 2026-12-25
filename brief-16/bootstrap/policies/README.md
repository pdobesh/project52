# Policies of the roles under /rl/ds/

`../roles.tf` reads this folder and `brief-17` to `brief-20/bootstrap/`. Nothing is copied. `../rules.py` checks the
result; `../tests/golden/` holds every role and every managed policy as it will be applied, with `<ACCT>` for the account.

| File | Content |
|---|---|
| `brief-NN/bootstrap/roles.yaml` | the new roles of a brief: description and trust |
| `brief-NN/bootstrap/policies/<role>.json.tftpl` | the inline policy of such a role |
| `brief-NN/bootstrap/policies/<role>.brief-NN.json.tftpl` | a part: more rights for one of the four roles of Brief 16 |

Template variables: `partition`, `region`, `account_id`, `registry_bucket`, `runs_bucket`, `holdout_bucket`,
`state_bucket`. Only `${name}`: no function and no directive.

## roles.yaml

```yaml
roles:
  rl-ds-fn-model:
    description: "Brief 17: ..."
    trust:
      - service: lambda.amazonaws.com
```

Allowed entries of `trust`:

- `service: lambda.amazonaws.com`, only for `rl-ds-fn-*`
- `github: {ref: refs/heads/main, workflow_file: <file>.yml}`
- `github: {environment: <name>, workflow_file: <file>.yml}`
- `github: {event: pull_request, workflow: <name of the workflow>}`, only for `rl-ds-ci-plan`
- `identities: owner_operator`, only for `rl-ds-operator`

Which role has which brief, workflow file and subject is the table in `ds-interfaces-v1.md`, section 3; `rules.py`
holds a copy. A role that is not in it is refused.

## Rules for a part

- Allow statements only, each with a `Sid` of its own, `Action` and `Resource`.
- No IAM or STS action. The one `iam:PassRole` is the managed policy `rl-ds-pass-role`.
- No wildcard in an action. A resource names one thing: `*` stands only after a full name (`/aws/lambda/rl-ds-model:*`)
  or a prefix in a bucket (`<bucket>/packages/17-serve/*`), never `rl-ds-*`.
- One exception: `rl-ds-fn-monitor` reads `batches/*`, `labels/*` and `index.json` of a drill run, with the run ID written
  as `drill/dr-????????T??????Z-????????/`. A `*` in its place matches `/` too and would open `result/`.
- Only resources of this lab: names with `rl-ds-` or `/rl/ds/`.
- S3 statements carry `s3:ResourceAccount`, except `s3:CreateBucket`.
- `lambda:AddPermission` carries `lambda:Principal` = `events.amazonaws.com`. IAM has no condition for the ARN of the
  rule, so the stack itself sets `source_arn`; without it a rule of another account could call the function.
- `cloudwatch:PutMetricData` carries `cloudwatch:namespace` = `RL/DS`, only in `rl-ds-fn-monitor` and `rl-ds-operator`.
- At most 6,144 characters. Each part is a managed policy of its own.

An action without a resource type needs a line in `STAR_ACTIONS` in `rules.py`: ask the Brief 16 session.

EC2 of the sandbox network (approved by the owner on 2026-12-25): the `Describe*` calls of `EC2_READS` on `*` with the
Region condition; `vpc/*`, `subnet/*` and `security-group/*` only with both tags `ManagedBy` = `20-sandbox` and `Repo` =
`project52`, in `rl-ds-ci-apply` (`ec2:DescribeVpcAttribute` also in `rl-ds-ci-plan`); and the `NetworkInterfaces`
statement of `rl-ds-fn-sandbox`, exactly as written in `SANDBOX_INTERFACES`.

A probe bucket `rl-ds-probe-<name>-<account>-eu-north-1` may carry digits in its name, in `rl-ds-operator` only.

## After a change

In `brief-16/`, with Terraform on the PATH and after `init -backend=false` in `bootstrap/`:

```bash
python -m bootstrap.golden --write
python -m bootstrap.golden --sizes
```

Read the diff of the golden files before you commit it. It is the text of the review.
