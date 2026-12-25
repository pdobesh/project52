# Stack `16-base`

The storage that Briefs 16 to 20 share. Names, keys and writers come from `ds-interfaces-v1.md`, section 3. Other
stacks find these resources by name. The stack has no inputs and no outputs; the account ID comes from the caller
identity. Nothing has been applied yet.

## What it creates (16 resources)

| Resource | Name | Settings |
|---|---|---|
| Bucket | `rl-ds-registry-<account>-eu-north-1` | versioning, public access blocked, `BucketOwnerEnforced`, encryption with the S3-managed key, bucket policy, `force_destroy = false` |
| Bucket | `rl-ds-runs-<account>-eu-north-1` | the same |
| Table | `rl-ds-registry` | keys `model_id` and `item_id` (`version#<artefact_sha256>` or `alias#<name>`), on demand |
| Table | `rl-ds-locks` | key `lock_id`, on demand; the lease is the item `bedrock-queue` |
| Table | `rl-ds-budget` | key `budget_id`, on demand; one counter per brief |
| Parameter | `/rl/ds/bedrock/rpm_cap` | `String`, value `8` |

The interfaces name the values of the registry's sort key, not the attribute. `item_id` is the name chosen here; the
owner approves it with this stack, because a later change of a key replaces the table.

## Who may write where

The bucket policies hold Deny statements only. The rights themselves are in the policies of the roles.

- **TLS only.** A request without TLS is refused.
- **One writer per prefix.** `s3:PutObject` below a prefix is refused for everybody except its role. The role is named
  in the condition `aws:PrincipalArn`, not in `Principal`: S3 refuses a policy whose `Principal` names a role that does
  not exist, and most of these roles come later. A condition is only compared text.
- **Write-once** below `snapshots/`, `models/` and `runs/`: a write without `If-None-Match` is refused, and with it S3
  refuses a key that exists. The lab's own roles (`/rl/ds/`) may not delete there either, because a deleted key could be
  written again. Starting a multipart upload and sending its parts takes no such header, so the policy leaves these
  calls out; completing the upload needs the header.
- **The owner's teardown stays possible.** No statement refuses a bucket action (policy, versioning, delete) over TLS,
  and an administrator role outside `/rl/ds/` may delete every version. It may not write into a prefix of a role.

What this does not do: an administrator can change the policy, so this is a guard against mistakes and against the
lab's own roles, not a proof of integrity. `CopyObject` does not work below the write-once prefixes. A prefix that the
interfaces do not list has no guard here. The rule was tested offline; probe test 3 checks the refusal on the account.

## Monthly cost

An estimate, not a measurement. No resource here has an hourly or a fixed fee. Unit prices are approximate list prices
written from memory, not looked up for `eu-north-1`: check the AWS price pages before you rely on them.

| Item | Assumption for one month | Unit price | USD |
|---|---|---|---|
| S3 storage | 5 GB with old versions: 30 packages of about 100 MB, models, results | 0.023 per GB | 0.12 |
| S3 writes and lists | 20,000: about 9,400 calls with one object each, logs, drills | 0.005 per 1,000 | 0.10 |
| S3 reads | 50,000 | 0.0004 per 1,000 | 0.02 |
| DynamoDB writes | 25,000: 9,400 counted calls, a renewal per minute for 20 hours, registry items | 0.65 per million | 0.02 |
| DynamoDB reads | 100,000 | 0.13 per million | 0.02 |
| DynamoDB storage | far below 1 GB | 0.25 per GB | 0.00 |
| Parameter | one standard parameter | free | 0.00 |
| **Total** | | | **about 0.30** |

The whole call plan of the lab (9,400 calls) is counted in one month here, so most months cost less. The largest item
that can grow is storage: every changed package stays as an object of up to 60 MB until the teardown.

## Checks

```bash
cd /mnt/c/pokusy/project52
terraform.exe fmt -check -recursive brief-16/infra
terraform.exe -chdir=brief-16/infra/16-base init -backend=false -lockfile=readonly
terraform.exe -chdir=brief-16/infra/16-base validate
terraform.exe -chdir=brief-16/infra/16-base test
```

The tests use a mocked provider and compare both bucket policies with `tests/golden/`.
`brief-16/tests/test_infra_bucket_policies.py` evaluates the same files against the table in the interfaces.

## Deployment

`.github/workflows/terraform.yml` plans with `rl-ds-ci-plan` and applies with `rl-ds-ci-apply` after the owner approves
the environment `ds`. The bootstrap comes first, because it creates both roles. Removing the stack:
`brief-16/ops/README.md`.
