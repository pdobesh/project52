# The policy, X, delta and the limit of the chart are in the zips, not in variables, so that a hash covers them.
# Memory and timeouts are assumptions until probe 1 and the first replay have run.

locals {
  functions = {
    "rl-ds-decide" = {
      handler = "b18_decide.handler.handler"
      timeout = 10
      environment = {
        RUNS_BUCKET       = local.bucket_names["runs"]
        ESCALATIONS_TABLE = aws_dynamodb_table.escalations.name
        MODE_PARAMETER    = aws_ssm_parameter.cascade_mode.name
      }
    }
    # Below the 60 seconds of the schedule, so that two runs never overlap.
    "rl-ds-audit" = {
      handler = "b18_audit.handler.handler"
      timeout = 50
      environment = {
        RUNS_BUCKET    = local.bucket_names["runs"]
        MODE_PARAMETER = aws_ssm_parameter.cascade_mode.name
      }
    }
  }
}

# Made here and not by Lambda, so that a destroy removes them. The roles may not create a log group.
resource "aws_cloudwatch_log_group" "this" {
  for_each = local.functions

  name              = "/aws/lambda/${each.key}"
  retention_in_days = 30
}

resource "aws_lambda_function" "this" {
  for_each = local.functions

  function_name = each.key
  role          = "${local.role_arn_prefix}${replace(each.key, "rl-ds-", "rl-ds-fn-")}"
  runtime       = "python3.12"
  architectures = ["x86_64"]
  handler       = each.value.handler
  s3_bucket     = local.bucket_names["registry"]
  s3_key        = var.package_keys[each.key]
  publish       = true
  memory_size   = 512
  timeout       = each.value.timeout

  environment {
    variables = each.value.environment
  }

  depends_on = [aws_cloudwatch_log_group.this]
}

# A late second try would overlap with the next run; the next run catches up anyway.
resource "aws_lambda_function_event_invoke_config" "audit" {
  function_name                = aws_lambda_function.this["rl-ds-audit"].function_name
  maximum_retry_attempts       = 0
  maximum_event_age_in_seconds = 60
}

resource "aws_cloudwatch_event_rule" "audit" {
  name                = "rl-ds-audit"
  description         = "Audit of the automated decisions, every minute"
  schedule_expression = "rate(1 minute)"
}

resource "aws_cloudwatch_event_target" "audit" {
  rule = aws_cloudwatch_event_rule.audit.name
  arn  = aws_lambda_function.this["rl-ds-audit"].arn

  # The first event must find the permission.
  depends_on = [aws_lambda_permission.audit, aws_lambda_function_event_invoke_config.audit]
}

resource "aws_lambda_permission" "audit" {
  statement_id  = "schedule"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.this["rl-ds-audit"].function_name
  principal     = "events.amazonaws.com"
  source_arn    = aws_cloudwatch_event_rule.audit.arn
}
