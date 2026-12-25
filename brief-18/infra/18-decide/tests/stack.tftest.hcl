# No AWS: the provider is mocked. It checks the account in an ARN and refuses <ACCT>, so the word "third-party", which it
# accepts, stands for the account here. The golden file keeps <ACCT>.
mock_provider "aws" {
  mock_data "aws_caller_identity" {
    defaults = { account_id = "third-party" }
  }
  mock_data "aws_partition" {
    defaults = { partition = "aws" }
  }
}

variables {
  package_keys = {
    "rl-ds-audit"  = "packages/18-decide/aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa.zip"
    "rl-ds-decide" = "packages/18-decide/dddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddd.zip"
  }
}

run "holdout_bucket" {
  command = plan

  assert {
    condition     = aws_s3_bucket.holdout.bucket == "rl-ds-holdout-third-party-eu-north-1"
    error_message = "The bucket name differs from ds-interfaces-v1.md, section 3."
  }
  assert {
    condition     = aws_s3_bucket.holdout.force_destroy == false
    error_message = "force_destroy must stay false."
  }
  assert {
    condition = (
      aws_s3_bucket_public_access_block.holdout.block_public_acls &&
      aws_s3_bucket_public_access_block.holdout.block_public_policy &&
      aws_s3_bucket_public_access_block.holdout.ignore_public_acls &&
      aws_s3_bucket_public_access_block.holdout.restrict_public_buckets
    )
    error_message = "Public access must be blocked."
  }
  assert {
    condition     = aws_s3_bucket_versioning.holdout.versioning_configuration[0].status == "Enabled"
    error_message = "Without versions a replaced label file would leave no trace."
  }
  assert {
    condition     = one(aws_s3_bucket_ownership_controls.holdout.rule).object_ownership == "BucketOwnerEnforced"
    error_message = "Access lists are switched off."
  }
}

run "holdout_policy" {
  command = plan

  # The whole policy, compared with a golden file.
  assert {
    condition = (
      jsonencode(jsondecode(aws_s3_bucket_policy.holdout.policy)) ==
      jsonencode(jsondecode(replace(file("tests/golden/holdout-bucket-policy.json"), "<ACCT>", "third-party")))
    )
    error_message = "The bucket policy differs from its golden file. If the change is meant, change the file too."
  }
  # The two rules that must hold even when somebody updates the golden file.
  assert {
    condition = [
      for item in jsondecode(aws_s3_bucket_policy.holdout.policy).Statement : item.Condition
      if contains(flatten([item.Action]), "s3:GetObject")
    ] == [{ ArnNotEquals = { "aws:PrincipalArn" = "arn:aws:iam::third-party:role/rl/ds/rl-ds-ci-holdout" } }]
    error_message = "Exactly one statement denies reads, and its one exception is rl-ds-ci-holdout."
  }
  assert {
    condition = alltrue([
      for action in flatten([
        for item in jsondecode(aws_s3_bucket_policy.holdout.policy).Statement : item.Action
        if !can(item.Condition.Bool)
      ]) : can(regex("^s3:(GetObject[A-Za-z]*|PutObject)$", action))
    ])
    error_message = "Only reads and writes of objects may be denied, or the owner is locked out of the bucket."
  }
}

run "functions" {
  command = plan

  assert {
    condition = { for name, item in aws_lambda_function.this : name => item.role } == {
      "rl-ds-audit"  = "arn:aws:iam::third-party:role/rl/ds/rl-ds-fn-audit"
      "rl-ds-decide" = "arn:aws:iam::third-party:role/rl/ds/rl-ds-fn-decide"
    }
    error_message = "Each function has its own runtime role."
  }
  assert {
    condition = alltrue([for item in aws_lambda_function.this :
      item.runtime == "python3.12" && item.architectures == tolist(["x86_64"]) && item.publish &&
      item.memory_size <= 2048 && item.reserved_concurrent_executions == null
    ])
    error_message = "Python 3.12 on x86_64, published, at most 2,048 MB, no reserved concurrency."
  }
  assert {
    condition = alltrue([for name, item in aws_lambda_function.this :
      item.s3_bucket == "rl-ds-registry-third-party-eu-north-1" && item.s3_key == var.package_keys[name]
    ])
    error_message = "Each function gets its own zip."
  }
  assert {
    condition = (
      aws_lambda_function.this["rl-ds-decide"].environment[0].variables == tomap({
        RUNS_BUCKET       = "rl-ds-runs-third-party-eu-north-1"
        ESCALATIONS_TABLE = "rl-ds-escalations"
        MODE_PARAMETER    = "/rl/ds/cascade/mode"
      }) &&
      aws_lambda_function.this["rl-ds-audit"].environment[0].variables == tomap({
        RUNS_BUCKET    = "rl-ds-runs-third-party-eu-north-1"
        MODE_PARAMETER = "/rl/ds/cascade/mode"
      })
    )
    error_message = "The functions get names only: no policy, label or stream."
  }
  assert {
    condition = { for name, item in aws_cloudwatch_log_group.this : item.name => item.retention_in_days } == {
      "/aws/lambda/rl-ds-audit"  = 30
      "/aws/lambda/rl-ds-decide" = 30
    }
    error_message = "Terraform makes both log groups, so that a destroy removes them."
  }
}

run "schedule" {
  command = plan

  assert {
    condition = (
      aws_cloudwatch_event_rule.audit.name == "rl-ds-audit" &&
      aws_cloudwatch_event_rule.audit.schedule_expression == "rate(1 minute)" &&
      aws_cloudwatch_event_target.audit.rule == "rl-ds-audit"
    )
    error_message = "The rule rl-ds-audit runs every minute."
  }
  assert {
    condition = (
      aws_lambda_function.this["rl-ds-audit"].timeout < 60 &&
      aws_lambda_function_event_invoke_config.audit.maximum_retry_attempts == 0
    )
    error_message = "Two runs of the audit must not overlap."
  }
  assert {
    condition = (
      aws_lambda_permission.audit.principal == "events.amazonaws.com" &&
      aws_lambda_permission.audit.function_name == "rl-ds-audit"
    )
    error_message = "Only EventBridge starts the audit."
  }
}

run "tables_mode_and_alarm" {
  command = plan

  assert {
    condition = (
      aws_dynamodb_table.holdout_reads.name == "rl-ds-holdout-reads" &&
      aws_dynamodb_table.holdout_reads.hash_key == "artefact_sha256" &&
      aws_dynamodb_table.holdout_reads.range_key == null
    )
    error_message = "One read per artefact: the policy must not be a part of the key."
  }
  assert {
    condition = (
      aws_dynamodb_table.escalations.name == "rl-ds-escalations" &&
      aws_dynamodb_table.escalations.hash_key == "run_id" && aws_dynamodb_table.escalations.range_key == "task_id"
    )
    error_message = "The drill repeats the tasks, so an escalation needs the run and the task."
  }
  assert {
    condition = alltrue([for table in [aws_dynamodb_table.holdout_reads, aws_dynamodb_table.escalations] :
      table.billing_mode == "PAY_PER_REQUEST"
    ])
    error_message = "A table with provisioned capacity is billed by the hour."
  }
  assert {
    condition = (
      aws_ssm_parameter.cascade_mode.name == "/rl/ds/cascade/mode" && aws_ssm_parameter.cascade_mode.type == "String" &&
      nonsensitive(aws_ssm_parameter.cascade_mode.value) == "escalate_all"
    )
    error_message = "The mode starts as escalate_all."
  }
  assert {
    condition = (
      aws_cloudwatch_metric_alarm.decide_audit.alarm_name == "rl-ds-decide-audit" &&
      aws_cloudwatch_metric_alarm.decide_audit.namespace == "RL/DS" &&
      aws_cloudwatch_metric_alarm.decide_audit.threshold == 6 &&
      aws_cloudwatch_metric_alarm.decide_audit.comparison_operator == "GreaterThanOrEqualToThreshold" &&
      aws_cloudwatch_metric_alarm.decide_audit.treat_missing_data == "notBreaching" &&
      aws_cloudwatch_metric_alarm.decide_audit.alarm_actions == null
    )
    error_message = "The alarm watches the limit 6 of the chart and starts nothing."
  }
}

run "refuses_a_missing_package" {
  command         = plan
  expect_failures = [var.package_keys]

  variables {
    package_keys = {
      "rl-ds-decide" = "packages/18-decide/dddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddd.zip"
    }
  }
}

run "refuses_a_foreign_package" {
  command         = plan
  expect_failures = [var.package_keys]

  variables {
    package_keys = {
      "rl-ds-audit"  = "packages/17-serve/aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa.zip"
      "rl-ds-decide" = "packages/18-decide/dddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddd.zip"
    }
  }
}
