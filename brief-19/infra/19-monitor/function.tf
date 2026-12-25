# Created before the function: the role cannot create log groups, so it does not come back after a destroy.
resource "aws_cloudwatch_log_group" "monitor" {
  name              = "/aws/lambda/${local.name}"
  retention_in_days = 14
}

resource "aws_lambda_function" "monitor" {
  function_name = local.name
  role          = local.role_arn
  runtime       = "python3.12"
  architectures = ["x86_64"]
  handler       = "b19_monitor.handler.lambda_handler"
  memory_size   = 1024
  timeout       = 300
  publish       = true

  # New content means a new key, so no source_code_hash and no data source on the object.
  s3_bucket = local.registry_bucket
  s3_key    = "packages/19-monitor/${var.package_sha256}.zip"

  environment {
    variables = {
      RUNS_BUCKET          = local.runs_bucket
      INPUT_PREFIX         = var.input_prefix
      PACKAGE_SHA256       = var.package_sha256
      PLAN_SHA256          = var.plan_sha256
      OPENBLAS_NUM_THREADS = "1"
    }
  }

  depends_on = [aws_cloudwatch_log_group.monitor]
}

# The next scheduled run comes 15 minutes later anyway.
resource "aws_lambda_function_event_invoke_config" "monitor" {
  function_name                = aws_lambda_function.monitor.function_name
  maximum_retry_attempts       = 0
  maximum_event_age_in_seconds = 300
}
