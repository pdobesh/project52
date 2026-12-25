# The bucket policies hold Deny statements only: the rights themselves are in the policies of the roles.
#
# Roles that do not exist yet: a role is named in the condition key aws:PrincipalArn, never in Principal. S3 refuses
# a policy whose Principal names a missing role; a condition is only compared text.
#
# The owner's teardown: no statement denies a bucket action (policy, versioning, delete) to anybody, and objects may be
# deleted by everybody whom IAM allows, except by the lab's own roles below the write-once prefixes. An administrator can
# therefore always empty and remove the buckets, but cannot write an object into a prefix that belongs to a role.
#
# Write-once: S3 refuses a write without If-None-Match, and with it S3 refuses a key that exists. Without a rule
# against deletes a role could delete an object and write the key again. Creating and uploading parts takes no such
# header, so the condition s3:ObjectCreationOperation leaves these calls out; completing the upload needs the header.
# CopyObject does not work below these prefixes.

locals {
  object_arns = {
    for bucket, name in local.bucket_names : bucket => "arn:${local.partition}:s3:::${name}"
  }
  role_arn_prefix = "arn:${local.partition}:iam::${local.account_id}:role/rl/ds/"

  bucket_policies = {
    for bucket, name in local.bucket_names : bucket => {
      Version = "2012-10-17"
      Statement = concat(
        [
          {
            Sid       = "DenyInsecureTransport"
            Effect    = "Deny"
            Principal = "*"
            Action    = "s3:*"
            Resource  = [local.object_arns[bucket], "${local.object_arns[bucket]}/*"]
            Condition = { Bool = { "aws:SecureTransport" = "false" } }
          },
          {
            Sid       = "DenyOverwrite"
            Effect    = "Deny"
            Principal = "*"
            Action    = "s3:PutObject"
            Resource  = [for prefix in local.write_once[bucket] : "${local.object_arns[bucket]}/${prefix}*"]
            Condition = {
              Null = { "s3:if-none-match" = "true" }
              Bool = { "s3:ObjectCreationOperation" = "true" }
            }
          },
          {
            Sid       = "DenyDeleteByLabRoles"
            Effect    = "Deny"
            Principal = "*"
            Action    = ["s3:DeleteObject", "s3:DeleteObjectVersion"]
            Resource  = [for prefix in local.write_once[bucket] : "${local.object_arns[bucket]}/${prefix}*"]
            Condition = { ArnLike = { "aws:PrincipalArn" = "${local.role_arn_prefix}*" } }
          },
        ],
        [
          for role, prefixes in local.writers[bucket] : {
            Sid       = "OnlyWriter${replace(title(replace(role, "-", " ")), " ", "")}"
            Effect    = "Deny"
            Principal = "*"
            Action    = "s3:PutObject"
            Resource  = [for prefix in prefixes : "${local.object_arns[bucket]}/${prefix}*"]
            Condition = { ArnNotEquals = { "aws:PrincipalArn" = "${local.role_arn_prefix}${role}" } }
          }
        ],
      )
    }
  }
}

resource "aws_s3_bucket_policy" "this" {
  for_each = local.bucket_names

  bucket = aws_s3_bucket.this[each.key].id
  policy = jsonencode(local.bucket_policies[each.key])

  # S3 refuses two changes of one bucket's access settings at the same time.
  depends_on = [aws_s3_bucket_public_access_block.this, aws_s3_bucket_ownership_controls.this]
}
