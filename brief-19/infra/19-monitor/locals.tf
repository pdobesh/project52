data "aws_caller_identity" "current" {}
data "aws_partition" "current" {}

# The other stacks are found by name, never by remote state (ds-interfaces-v1.md, section 3).
locals {
  region     = "eu-north-1"
  account_id = data.aws_caller_identity.current.account_id
  partition  = data.aws_partition.current.partition

  tags = {
    Project   = "aws-reliability-lab"
    Repo      = "project52"
    ManagedBy = "19-monitor"
  }

  name            = "rl-ds-monitor"
  role_arn        = "arn:${local.partition}:iam::${local.account_id}:role/rl/ds/rl-ds-fn-monitor"
  registry_bucket = "rl-ds-registry-${local.account_id}-${local.region}"
  runs_bucket     = "rl-ds-runs-${local.account_id}-${local.region}"
}
