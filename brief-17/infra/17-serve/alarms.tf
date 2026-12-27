# Exactly two alarms, both on the alias, and one rule that sends their ALARM state to the rollback function.

resource "aws_cloudwatch_metric_alarm" "errors" {
  alarm_name          = "rl-ds-model-errors"
  namespace           = "AWS/Lambda"
  metric_name         = "Errors"
  statistic           = "Sum"
  period              = 60
  evaluation_periods  = 1
  datapoints_to_alarm = 1
  threshold           = 1
  comparison_operator = "GreaterThanOrEqualToThreshold"
  treat_missing_data  = "notBreaching"
  dimensions = {
    FunctionName = aws_lambda_function.model.function_name
    Resource     = "${aws_lambda_function.model.function_name}:${aws_lambda_alias.live.name}"
  }
}

# p95 and not the maximum (one late request) or the average (diluted at weight 0.10).
resource "aws_cloudwatch_metric_alarm" "duration" {
  alarm_name          = "rl-ds-model-duration"
  namespace           = "AWS/Lambda"
  metric_name         = "Duration"
  extended_statistic  = "p95"
  period              = 60
  evaluation_periods  = 1
  datapoints_to_alarm = 1
  threshold           = 1000
  comparison_operator = "GreaterThanThreshold"
  treat_missing_data  = "notBreaching"
  dimensions = {
    FunctionName = aws_lambda_function.model.function_name
    Resource     = "${aws_lambda_function.model.function_name}:${aws_lambda_alias.live.name}"
  }
}

resource "aws_cloudwatch_event_rule" "rollback" {
  name = local.rollback_function
  event_pattern = jsonencode({
    source        = ["aws.cloudwatch"]
    "detail-type" = ["CloudWatch Alarm State Change"]
    detail = {
      alarmName = [aws_cloudwatch_metric_alarm.errors.alarm_name, aws_cloudwatch_metric_alarm.duration.alarm_name]
      state     = { value = ["ALARM"] }
    }
  })
}

resource "aws_cloudwatch_event_target" "rollback" {
  rule = aws_cloudwatch_event_rule.rollback.name
  arn  = aws_lambda_function.rollback.arn
}

resource "aws_lambda_permission" "events" {
  statement_id  = "AllowRollbackRule"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.rollback.function_name
  principal     = "events.amazonaws.com"
  source_arn    = aws_cloudwatch_event_rule.rollback.arn
}
