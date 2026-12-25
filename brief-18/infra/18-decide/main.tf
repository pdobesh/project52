# The decision stack of Brief 18. holdout.tf: the sealed bucket. functions.tf: rl-ds-decide, rl-ds-audit and the
# schedule. tables.tf: the two tables, the mode and the alarm. Roles come from the bootstrap and the buckets
# rl-ds-runs and rl-ds-registry from 16-base; both are found by name, never by remote state.

data "aws_caller_identity" "current" {}
data "aws_partition" "current" {}

locals {
  region     = "eu-north-1"
  account_id = data.aws_caller_identity.current.account_id
  partition  = data.aws_partition.current.partition

  tags = {
    Project   = "aws-reliability-lab"
    Repo      = "project52"
    ManagedBy = "18-decide"
  }

  bucket_names = {
    for name in ["holdout", "registry", "runs"] : name => "rl-ds-${name}-${local.account_id}-${local.region}"
  }
  role_arn_prefix = "arn:${local.partition}:iam::${local.account_id}:role/rl/ds/"
}
