# No AWS: the provider is mocked. The account is "aws", not <ACCT>: the provider checks the form of an ARN.
mock_provider "aws" {
  mock_data "aws_caller_identity" {
    defaults = { account_id = "aws" }
  }
  mock_data "aws_partition" {
    defaults = { partition = "aws" }
  }
  mock_resource "aws_lambda_function" {
    defaults = { arn = "arn:aws:lambda:eu-north-1:aws:function:mock", version = "1" }
  }
  mock_resource "aws_cloudwatch_event_rule" {
    defaults = { arn = "arn:aws:events:eu-north-1:aws:rule/mock" }
  }
}

variables {
  package_keys = {
    "rl-ds-model"          = "packages/17-serve/model.zip"
    "rl-ds-model-rollback" = "packages/17-serve/rollback.zip"
  }
}

run "functions" {
  command = apply

  assert {
    condition     = aws_lambda_function.model.publish && aws_lambda_alias.live.name == "live"
    error_message = "rl-ds-model publishes versions and has the alias live."
  }
  assert {
    condition = alltrue([for item in [aws_lambda_function.model, aws_lambda_function.rollback] :
      item.runtime == "python3.12" && item.architectures == tolist(["x86_64"])
    ])
    error_message = "All functions are Python 3.12 on x86_64."
  }
  assert {
    condition     = aws_lambda_function.model.timeout == 10 && aws_lambda_function.model.memory_size == 1024
    error_message = "The timeout stays well above the 2 s of the slow defect."
  }
  assert {
    condition = aws_lambda_function.rollback.environment[0].variables == tomap({
      MODEL_FUNCTION_NAME = "rl-ds-model"
      MODEL_ALIAS         = "live"
      REGISTRY_TABLE      = "rl-ds-registry"
      MODEL_ID            = "triage-clf"
    })
    error_message = "The rollback function reads these four variables."
  }
  assert {
    condition     = alltrue([for group in aws_cloudwatch_log_group.function : group.retention_in_days == 30])
    error_message = "Log groups are kept for 30 days."
  }
  assert {
    condition     = aws_ssm_parameter.enabled.name == "/rl/ds/model/enabled" && nonsensitive(aws_ssm_parameter.enabled.value) == "false"
    error_message = "The switch starts off."
  }
}

run "alarms_and_rule" {
  command = apply

  assert {
    condition = alltrue([for item in [aws_cloudwatch_metric_alarm.errors, aws_cloudwatch_metric_alarm.duration] :
      item.dimensions["Resource"] == "rl-ds-model:live" && item.treat_missing_data == "notBreaching" && item.period == 60
    ])
    error_message = "Both alarms watch the alias, once a minute."
  }
  assert {
    condition = (
      aws_cloudwatch_metric_alarm.errors.threshold == 1 &&
      aws_cloudwatch_metric_alarm.duration.extended_statistic == "p95" &&
      aws_cloudwatch_metric_alarm.duration.threshold == 1000
    )
    error_message = "Errors: at least 1 a minute. Duration: p95 above 1000 ms."
  }
  assert {
    condition     = jsondecode(aws_cloudwatch_event_rule.rollback.event_pattern).detail.state.value == ["ALARM"]
    error_message = "The rule reacts to ALARM only."
  }
  assert {
    condition = (
      aws_lambda_permission.events.principal == "events.amazonaws.com" &&
      aws_lambda_permission.events.source_arn == aws_cloudwatch_event_rule.rollback.arn
    )
    error_message = "Only this rule may invoke the rollback function."
  }
}
