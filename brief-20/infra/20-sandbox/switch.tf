# Off after the first apply. Only the owner changes the value; an apply never overwrites it.
resource "aws_ssm_parameter" "switch" {
  name  = local.switch_parameter
  type  = "String"
  value = "false"

  lifecycle {
    ignore_changes = [value]
  }
}
