# Names only, no ARNs: an ARN holds the account ID.
output "function_name" {
  value = aws_lambda_function.monitor.function_name
}

output "rule_name" {
  value = aws_cloudwatch_event_rule.monitor.name
}

output "switch_name" {
  value = aws_ssm_parameter.enabled.name
}

output "alarm_names" {
  value = sort([for alarm in aws_cloudwatch_metric_alarm.monitor : alarm.alarm_name])
}
