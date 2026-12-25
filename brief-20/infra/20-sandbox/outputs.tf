# Names and IDs only: an ARN would carry the account ID.
output "analyst_function_name" {
  value = aws_lambda_function.analyst.function_name
}

output "sandbox_function_name" {
  value = aws_lambda_function.sandbox.function_name
}

output "vpc_id" {
  value = aws_vpc.sandbox.id
}

output "security_group_id" {
  value = aws_security_group.sandbox.id
}

output "switch_parameter_name" {
  value = aws_ssm_parameter.switch.name
}
