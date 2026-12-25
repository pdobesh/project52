# Four alarms, no actions, no dimensions, no metric math.
locals {
  alarms = {
    "data-drift"       = { metric = "DataDriftAlerts", period = 900, periods = 1, compare = "GreaterThanOrEqualToThreshold", missing = "notBreaching" }
    "prediction-drift" = { metric = "PredictionDriftAlerts", period = 900, periods = 1, compare = "GreaterThanOrEqualToThreshold", missing = "notBreaching" }
    "accuracy"         = { metric = "AccuracyAlerts", period = 900, periods = 1, compare = "GreaterThanOrEqualToThreshold", missing = "notBreaching" }
    # A beat comes every third period, so two missed invocations in a row raise it.
    "heartbeat" = { metric = "MonitorHeartbeat", period = 300, periods = 7, compare = "LessThanThreshold", missing = "breaching" }
  }
}

resource "aws_cloudwatch_metric_alarm" "monitor" {
  for_each = local.alarms

  alarm_name          = "${local.name}-${each.key}"
  namespace           = "RL/DS"
  metric_name         = each.value.metric
  statistic           = "Sum"
  period              = each.value.period
  evaluation_periods  = each.value.periods
  datapoints_to_alarm = each.value.periods
  threshold           = 1
  comparison_operator = each.value.compare
  treat_missing_data  = each.value.missing
}
