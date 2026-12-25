# The base stack of Briefs 16 to 20: names, owners of the prefixes and buckets. The bucket policies are in
# policies.tf, the tables and the parameter in tables.tf. Other stacks find everything by name.

data "aws_caller_identity" "current" {}
data "aws_partition" "current" {}

locals {
  region     = "eu-north-1"
  account_id = data.aws_caller_identity.current.account_id
  partition  = data.aws_partition.current.partition

  tags = {
    Project   = "aws-reliability-lab"
    Repo      = "project52"
    ManagedBy = "16-base"
  }

  # The policies take the names from here and not from the resources, so that a plan shows them whole.
  bucket_names = {
    for name in ["registry", "runs"] : name => "rl-ds-${name}-${local.account_id}-${local.region}"
  }

  # One writer per prefix (ds-interfaces-v1.md, section 3): role => prefixes.
  writers = {
    registry = {
      "rl-ds-ci-train"   = ["models/", "snapshots/"]
      "rl-ds-ci-release" = ["releases/"]
      "rl-ds-ci-apply"   = ["packages/"]
      "rl-ds-operator"   = ["probe/"]
    }
    runs = {
      "rl-ds-ci-eval"    = ["runs/"]
      "rl-ds-fn-model"   = ["inference-log/"]
      "rl-ds-ci-release" = ["labels/", "release-log/"]
      "rl-ds-fn-decide"  = ["decisions/"]
      "rl-ds-fn-audit"   = ["audit/"]
      "rl-ds-ci-holdout" = ["holdout-scores/"]
      "rl-ds-ci-drill"   = ["drill/"]
      "rl-ds-fn-monitor" = ["monitor/"]
      "rl-ds-fn-analyst" = ["exec/"]
      "rl-ds-ci-sandbox" = ["sandbox-drills/"]
    }
  }

  # An object below these prefixes is created once and never replaced.
  write_once = {
    registry = ["models/", "snapshots/"]
    runs     = ["runs/"]
  }
}

resource "aws_s3_bucket" "this" {
  for_each = local.bucket_names

  bucket = each.value
  # Always, by the lab settings. The owner empties the buckets with brief-16/ops/teardown.sh before a destroy.
  force_destroy = false
}

resource "aws_s3_bucket_public_access_block" "this" {
  for_each = local.bucket_names

  bucket                  = aws_s3_bucket.this[each.key].id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_ownership_controls" "this" {
  for_each = local.bucket_names

  bucket = aws_s3_bucket.this[each.key].id
  rule {
    object_ownership = "BucketOwnerEnforced"
  }
}

resource "aws_s3_bucket_versioning" "this" {
  for_each = local.bucket_names

  bucket = aws_s3_bucket.this[each.key].id
  versioning_configuration {
    status = "Enabled"
  }
}

resource "aws_s3_bucket_server_side_encryption_configuration" "this" {
  for_each = local.bucket_names

  bucket = aws_s3_bucket.this[each.key].id
  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
  }
}
