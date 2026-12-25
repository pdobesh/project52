locals {
  region = "eu-north-1"

  # The policy parts of the bootstrap grant the network actions by these tags.
  tags = {
    Project   = "aws-reliability-lab"
    Repo      = "project52"
    ManagedBy = "20-sandbox"
  }

  account_id = data.aws_caller_identity.current.account_id
  partition  = data.aws_partition.current.partition

  # Roles and buckets of 16-base and of the bootstrap are addressed by name; no IAM read is needed.
  role_prefix     = "arn:${local.partition}:iam::${local.account_id}:role/rl/ds"
  registry_bucket = "rl-ds-registry-${local.account_id}-${local.region}"
  runs_bucket     = "rl-ds-runs-${local.account_id}-${local.region}"

  sandbox_name     = "rl-ds-sandbox"
  analyst_name     = "rl-ds-analyst"
  switch_parameter = "/rl/ds/agent/enabled"

  # packages/20-sandbox/<sha256>.zip: the hash of the sandbox zip goes into every manifest.
  sandbox_package_sha256 = regex("([0-9a-f]{64})\\.zip$", var.package_keys["sandbox"])[0]
}
