# The log groups come before the functions, so that they vanish with them: the function roles
# cannot create a log group.
resource "aws_cloudwatch_log_group" "function" {
  for_each          = toset([local.sandbox_name, local.analyst_name])
  name              = "/aws/lambda/${each.key}"
  retention_in_days = var.log_retention_days
}

# Untrusted code. No environment variable, no reserved concurrency, no URL, no permission, no alias.
resource "aws_lambda_function" "sandbox" {
  function_name = local.sandbox_name
  role          = "${local.role_prefix}/rl-ds-fn-sandbox"
  runtime       = "python3.12"
  architectures = ["x86_64"]
  handler       = "b20_exec.lambda_sandbox.handler"
  memory_size   = 2048
  timeout       = 60
  s3_bucket     = local.registry_bucket
  s3_key        = var.package_keys["sandbox"]

  vpc_config {
    subnet_ids         = [aws_subnet.sandbox.id]
    security_group_ids = [aws_security_group.sandbox.id]
  }

  depends_on = [aws_cloudwatch_log_group.function]
}

# The only caller of the sandbox. Outside the VPC: it needs S3, SSM and the Lambda API.
resource "aws_lambda_function" "analyst" {
  function_name = local.analyst_name
  role          = "${local.role_prefix}/rl-ds-fn-analyst"
  runtime       = "python3.12"
  architectures = ["x86_64"]
  handler       = "b20_exec.lambda_analyst.handler"
  memory_size   = 512
  timeout       = 90
  s3_bucket     = local.registry_bucket
  s3_key        = var.package_keys["analyst"]

  environment {
    variables = {
      SWITCH_PARAM           = local.switch_parameter
      SANDBOX_FUNCTION       = aws_lambda_function.sandbox.function_name
      RUNS_BUCKET            = local.runs_bucket
      SANDBOX_PACKAGE_SHA256 = local.sandbox_package_sha256
    }
  }

  depends_on = [aws_cloudwatch_log_group.function]
}
