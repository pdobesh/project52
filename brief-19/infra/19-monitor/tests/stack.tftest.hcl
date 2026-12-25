# No AWS: the provider is mocked. The provider checks the form of an ARN, so the placeholder <ACCT> fails:
# mocked ARNs carry the account field "aws" and the caller identity is the documentation example.
mock_provider "aws" {
  mock_data "aws_caller_identity" {
    defaults = { account_id = "111122223333" }
  }
  mock_data "aws_partition" {
    defaults = { partition = "aws" }
  }
  mock_resource "aws_cloudwatch_event_rule" {
    defaults = { arn = "arn:aws:events:eu-north-1:aws:rule/rl-ds-monitor" }
  }
  mock_resource "aws_lambda_function" {
    defaults = { arn = "arn:aws:lambda:eu-north-1:aws:function:rl-ds-monitor" }
  }
}

variables {
  package_sha256 = "0000000000000000000000000000000000000000000000000000000000000001"
  plan_sha256    = "0000000000000000000000000000000000000000000000000000000000000002"
}

run "function" {
  command = apply # mocked: nothing is created

  assert {
    condition = (aws_lambda_function.monitor.function_name == "rl-ds-monitor"
      && aws_lambda_function.monitor.runtime == "python3.12"
      && tolist(aws_lambda_function.monitor.architectures) == tolist(["x86_64"])
      && aws_lambda_function.monitor.memory_size == 1024
      && aws_lambda_function.monitor.timeout == 300
    && aws_lambda_function.monitor.handler == "b19_monitor.handler.lambda_handler")
    error_message = "The function differs from the plan."
  }
  assert {
    condition = (aws_lambda_function.monitor.role == "arn:aws:iam::${local.account_id}:role/rl/ds/rl-ds-fn-monitor"
      && aws_lambda_function.monitor.s3_bucket == "rl-ds-registry-${local.account_id}-eu-north-1"
      && aws_lambda_function.monitor.s3_key == "packages/19-monitor/${var.package_sha256}.zip"
    && aws_lambda_function.monitor.environment[0].variables.RUNS_BUCKET == "rl-ds-runs-${local.account_id}-eu-north-1")
    error_message = "Role, package or bucket name is wrong."
  }
  assert {
    condition = (aws_lambda_function_event_invoke_config.monitor.maximum_retry_attempts == 0
    && aws_lambda_function_event_invoke_config.monitor.maximum_event_age_in_seconds == 300)
    error_message = "No retries of an invocation."
  }
  assert {
    condition = (aws_cloudwatch_log_group.monitor.name == "/aws/lambda/rl-ds-monitor"
    && aws_cloudwatch_log_group.monitor.retention_in_days == 14)
    error_message = "The log group keeps 14 days."
  }
  assert {
    condition = (aws_cloudwatch_event_rule.monitor.schedule_expression == "rate(15 minutes)"
      && aws_cloudwatch_event_rule.monitor.state == "ENABLED"
      && aws_lambda_permission.rule.principal == "events.amazonaws.com"
    && aws_lambda_permission.rule.source_arn == aws_cloudwatch_event_rule.monitor.arn)
    error_message = "Only this rule may invoke the function."
  }
  assert {
    condition     = aws_ssm_parameter.enabled.value == "false" && aws_ssm_parameter.enabled.type == "String"
    error_message = "The switch is created off."
  }
  assert {
    condition = local.tags == {
      Project = "aws-reliability-lab", Repo = "project52", ManagedBy = "19-monitor"
    }
    error_message = "Tags differ from ds-interfaces-v1.md."
  }
}

run "alarms" {
  command = plan

  assert {
    condition = { for key, alarm in aws_cloudwatch_metric_alarm.monitor : alarm.alarm_name => join(" ", [
      alarm.namespace, alarm.metric_name, alarm.statistic, alarm.period, alarm.evaluation_periods,
      alarm.datapoints_to_alarm, alarm.comparison_operator, alarm.threshold, alarm.treat_missing_data,
      ]) } == {
      "rl-ds-monitor-data-drift"       = "RL/DS DataDriftAlerts Sum 900 1 1 GreaterThanOrEqualToThreshold 1 notBreaching"
      "rl-ds-monitor-prediction-drift" = "RL/DS PredictionDriftAlerts Sum 900 1 1 GreaterThanOrEqualToThreshold 1 notBreaching"
      "rl-ds-monitor-accuracy"         = "RL/DS AccuracyAlerts Sum 900 1 1 GreaterThanOrEqualToThreshold 1 notBreaching"
      "rl-ds-monitor-heartbeat"        = "RL/DS MonitorHeartbeat Sum 300 7 7 LessThanThreshold 1 breaching"
    }
    error_message = "Exactly these four alarms."
  }
}

run "other_input_prefix_fails" {
  command = plan
  variables {
    input_prefix = "inference-log/"
  }
  expect_failures = [var.input_prefix]
}
