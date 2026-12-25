# The sealed labels of the holdout. The owner uploads labsim/triage-v1/labels.holdout.ndjson as rl-ds-operator; only
# rl-ds-ci-holdout reads it. The object is not a resource here: Terraform would read it and keep its hash in the state.
#
# The policy holds Deny statements only; the rights are in the policies of the roles. Roles are named in the condition
# key aws:PrincipalArn with their path, never in Principal, because S3 refuses a Principal that does not exist.
#
# The owner's way out: nobody is denied a bucket action (read or change the policy, read the configuration, list
# versions, delete), and nobody is denied to delete an object. So the plan role reads the configuration, and the owner
# can always empty and remove the bucket. The seal guards against mistakes and against the other roles, not against
# somebody who may change this policy.

locals {
  holdout_arn = "arn:${local.partition}:s3:::${local.bucket_names["holdout"]}"

  holdout_policy = {
    Version = "2012-10-17"
    Statement = [
      {
        Sid       = "DenyInsecureTransport"
        Effect    = "Deny"
        Principal = "*"
        Action    = "s3:*"
        Resource  = [local.holdout_arn, "${local.holdout_arn}/*"]
        Condition = { Bool = { "aws:SecureTransport" = "false" } }
      },
      {
        # HeadObject and the source of a copy need s3:GetObject, so they are denied too.
        Sid       = "OnlyReaderCiHoldout"
        Effect    = "Deny"
        Principal = "*"
        Action = [
          "s3:GetObject",
          "s3:GetObjectAttributes",
          "s3:GetObjectTorrent",
          "s3:GetObjectVersion",
          "s3:GetObjectVersionAttributes",
          "s3:GetObjectVersionForReplication",
          "s3:GetObjectVersionTorrent",
        ]
        Resource  = ["${local.holdout_arn}/*"]
        Condition = { ArnNotEquals = { "aws:PrincipalArn" = "${local.role_arn_prefix}rl-ds-ci-holdout" } }
      },
      {
        Sid       = "OnlyWriterOperator"
        Effect    = "Deny"
        Principal = "*"
        Action    = "s3:PutObject"
        Resource  = ["${local.holdout_arn}/*"]
        Condition = { ArnNotEquals = { "aws:PrincipalArn" = "${local.role_arn_prefix}rl-ds-operator" } }
      },
    ]
  }
}

# S3 encrypts with its own key by default; a customer KMS key would cost money every month.
resource "aws_s3_bucket" "holdout" {
  bucket = local.bucket_names["holdout"]
  # Always, by the lab settings. The owner deletes all versions first and then destroys the stack locally: ADR 0002.
  force_destroy = false
}

resource "aws_s3_bucket_public_access_block" "holdout" {
  bucket                  = aws_s3_bucket.holdout.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_ownership_controls" "holdout" {
  bucket = aws_s3_bucket.holdout.id
  rule {
    object_ownership = "BucketOwnerEnforced"
  }
}

# A second upload stays visible as a second version.
resource "aws_s3_bucket_versioning" "holdout" {
  bucket = aws_s3_bucket.holdout.id
  versioning_configuration {
    status = "Enabled"
  }
}

resource "aws_s3_bucket_policy" "holdout" {
  bucket = aws_s3_bucket.holdout.id
  policy = jsonencode(local.holdout_policy)

  # S3 refuses two changes of one bucket's access settings at the same time.
  depends_on = [aws_s3_bucket_public_access_block.holdout, aws_s3_bucket_ownership_controls.holdout]
}
