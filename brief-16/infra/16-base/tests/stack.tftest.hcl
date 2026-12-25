# No AWS: the provider is mocked. The account in the names is the placeholder of the lab rules.
mock_provider "aws" {
  mock_data "aws_caller_identity" {
    defaults = { account_id = "<ACCT>" }
  }
  mock_data "aws_partition" {
    defaults = { partition = "aws" }
  }
}

run "buckets" {
  command = plan

  assert {
    condition = { for key, bucket in aws_s3_bucket.this : key => bucket.bucket } == {
      registry = "rl-ds-registry-<ACCT>-eu-north-1"
      runs     = "rl-ds-runs-<ACCT>-eu-north-1"
    }
    error_message = "The bucket names differ from ds-interfaces-v1.md, section 3."
  }
  assert {
    condition     = alltrue([for bucket in aws_s3_bucket.this : bucket.force_destroy == false])
    error_message = "force_destroy must stay false."
  }
  assert {
    condition = alltrue([for block in aws_s3_bucket_public_access_block.this :
      block.block_public_acls && block.block_public_policy && block.ignore_public_acls && block.restrict_public_buckets
    ]) && length(aws_s3_bucket_public_access_block.this) == 2
    error_message = "Public access must be blocked on both buckets."
  }
  assert {
    condition = alltrue([for item in aws_s3_bucket_versioning.this :
      item.versioning_configuration[0].status == "Enabled"
    ]) && length(aws_s3_bucket_versioning.this) == 2
    error_message = "Both buckets are versioned."
  }
  assert {
    condition = alltrue([for item in aws_s3_bucket_server_side_encryption_configuration.this :
      one(one(item.rule).apply_server_side_encryption_by_default).sse_algorithm == "AES256"
    ]) && length(aws_s3_bucket_server_side_encryption_configuration.this) == 2
    error_message = "Encryption uses the key of S3; a customer KMS key costs money every month."
  }
  assert {
    condition = alltrue([for item in aws_s3_bucket_ownership_controls.this :
      one(item.rule).object_ownership == "BucketOwnerEnforced"
    ]) && length(aws_s3_bucket_ownership_controls.this) == 2
    error_message = "Access lists are switched off."
  }
}

# The whole policies, compared with golden files (tests/golden/).
run "bucket_policies" {
  command = plan

  assert {
    condition = alltrue([for name in ["registry", "runs"] :
      jsonencode(jsondecode(aws_s3_bucket_policy.this[name].policy)) ==
      jsonencode(jsondecode(file("tests/golden/${name}-bucket-policy.json")))
    ])
    error_message = "A bucket policy differs from its golden file. If the change is meant, change the file too."
  }
}

run "tables_and_parameter" {
  command = plan

  assert {
    condition = (
      aws_dynamodb_table.registry.name == "rl-ds-registry" &&
      aws_dynamodb_table.registry.hash_key == "model_id" &&
      aws_dynamodb_table.registry.range_key == "item_id"
    )
    error_message = "rl-ds-registry has the key model_id and a sort key."
  }
  assert {
    condition = (
      aws_dynamodb_table.locks.name == "rl-ds-locks" && aws_dynamodb_table.locks.hash_key == "lock_id" &&
      aws_dynamodb_table.budget.name == "rl-ds-budget" && aws_dynamodb_table.budget.hash_key == "budget_id"
    )
    error_message = "brief-16/evalqueue uses the keys lock_id and budget_id."
  }
  assert {
    condition = alltrue([for table in [aws_dynamodb_table.registry, aws_dynamodb_table.locks, aws_dynamodb_table.budget] :
      table.billing_mode == "PAY_PER_REQUEST"
    ])
    error_message = "A table with provisioned capacity is billed by the hour."
  }
  assert {
    condition = (
      aws_ssm_parameter.rpm_cap.name == "/rl/ds/bedrock/rpm_cap" &&
      nonsensitive(aws_ssm_parameter.rpm_cap.value) == "8" && aws_ssm_parameter.rpm_cap.type == "String"
    )
    error_message = "The queue sends at most 8 calls per minute."
  }
}
