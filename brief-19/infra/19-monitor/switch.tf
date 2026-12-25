# Created switched off. Only the owner changes the value, and a later apply leaves it alone.
resource "aws_ssm_parameter" "enabled" {
  name  = "/rl/ds/monitor/enabled"
  type  = "String"
  tier  = "Standard"
  value = "false"

  lifecycle {
    ignore_changes = [value]
  }
}
