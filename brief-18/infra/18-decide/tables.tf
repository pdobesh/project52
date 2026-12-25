# One item per artefact, written before the labels are read. The key is the artefact alone: a second policy for the
# same artefact would be a second look at the holdout. Replacing this table would forget the read, so a plan that
# destroys or replaces it is a stop for the owner.
resource "aws_dynamodb_table" "holdout_reads" {
  name         = "rl-ds-holdout-reads"
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "artefact_sha256"

  attribute {
    name = "artefact_sha256"
    type = "S"
  }
}

# The queue for a person. The drill runs the same tasks in every stream, so the task alone is no key.
resource "aws_dynamodb_table" "escalations" {
  name         = "rl-ds-escalations"
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "run_id"
  range_key    = "task_id"

  attribute {
    name = "run_id"
    type = "S"
  }
  attribute {
    name = "task_id"
    type = "S"
  }
}

# Starts safe. After that rl-ds-audit owns the value, and an apply must not switch it back.
resource "aws_ssm_parameter" "cascade_mode" {
  name        = "/rl/ds/cascade/mode"
  description = "certified or escalate_all; any other value means escalate_all"
  type        = "String"
  value       = "escalate_all"

  lifecycle {
    ignore_changes = [value]
  }
}

# rl-ds-audit writes the metric as a line of its log (embedded metric format). It has no dimensions: a stream ID would
# make 40 metrics. The alarm has no action: it is
# only seen in the console; the function itself switches the mode. The threshold is the limit of the
# chart in the analysis plan. Metric name: open question 9 of the plan.
resource "aws_cloudwatch_metric_alarm" "decide_audit" {
  alarm_name          = "rl-ds-decide-audit"
  alarm_description   = "The audit chart of the automated decisions reached its limit"
  namespace           = "RL/DS"
  metric_name         = "AuditCusum"
  statistic           = "Maximum"
  period              = 60
  evaluation_periods  = 1
  threshold           = 6
  comparison_operator = "GreaterThanOrEqualToThreshold"
  treat_missing_data  = "notBreaching"
}
