# Serving and rollback of the triage model (brief-17/PLAN.md, step 7). The roles come from the bootstrap of
# Brief 16, the buckets and the table from 16-base; all of them are found by name, never by remote state.

data "aws_caller_identity" "current" {}
data "aws_partition" "current" {}

variable "package_keys" {
  description = "File name of a package without .zip => object key in the registry bucket (brief-16/ops/packages.py)"
  type        = map(string)

  validation {
    condition     = alltrue([for name in ["rl-ds-model", "rl-ds-model-rollback"] : contains(keys(var.package_keys), name)])
    error_message = "package_keys needs rl-ds-model and rl-ds-model-rollback."
  }
}

locals {
  region     = "eu-north-1"
  account_id = data.aws_caller_identity.current.account_id
  partition  = data.aws_partition.current.partition

  tags = {
    Project   = "aws-reliability-lab"
    Repo      = "project52"
    ManagedBy = "17-serve"
  }

  model_function    = "rl-ds-model"
  rollback_function = "rl-ds-model-rollback"
  alias_name        = "live"
  model_id          = "triage-clf"
  registry_table    = "rl-ds-registry"
  registry_bucket   = "rl-ds-registry-${local.account_id}-${local.region}"
  runs_bucket       = "rl-ds-runs-${local.account_id}-${local.region}"
  role_prefix       = "arn:${local.partition}:iam::${local.account_id}:role/rl/ds/rl-ds-fn-"
}

# Before the functions, so that Lambda does not create a log group without retention.
resource "aws_cloudwatch_log_group" "function" {
  for_each = toset([local.model_function, local.rollback_function])

  name              = "/aws/lambda/${each.key}"
  retention_in_days = 30
}

# Off after the first apply. The owner switches it; Terraform never writes it back.
resource "aws_ssm_parameter" "enabled" {
  name        = "/rl/ds/model/enabled"
  description = "The model answers only when this is true; otherwise the rules do"
  type        = "String"
  value       = "false"

  lifecycle {
    ignore_changes = [value]
  }
}

# The first package holds no model. Later code and versions come from the release job.
resource "aws_lambda_function" "model" {
  function_name = local.model_function
  role          = "${local.role_prefix}model"
  runtime       = "python3.12"
  architectures = ["x86_64"]
  handler       = "b17_serve.handler.handler"
  s3_bucket     = local.registry_bucket
  s3_key        = var.package_keys[local.model_function]
  memory_size   = 1024
  timeout       = 10
  publish       = true

  environment {
    variables = {
      RUNS_BUCKET       = local.runs_bucket
      ENABLED_PARAMETER = aws_ssm_parameter.enabled.name
    }
  }

  lifecycle {
    ignore_changes = [s3_key, source_code_hash]
  }

  depends_on = [aws_cloudwatch_log_group.function]
}

# The release job and the rollback function move the alias and its weights.
resource "aws_lambda_alias" "live" {
  name             = local.alias_name
  function_name    = aws_lambda_function.model.function_name
  function_version = aws_lambda_function.model.version

  lifecycle {
    ignore_changes = [function_version, routing_config]
  }
}

resource "aws_lambda_function" "rollback" {
  function_name = local.rollback_function
  role          = "${local.role_prefix}model-rollback"
  runtime       = "python3.12"
  architectures = ["x86_64"]
  handler       = "b17_rollback.handler.handler"
  s3_bucket     = local.registry_bucket
  s3_key        = var.package_keys[local.rollback_function]
  memory_size   = 256
  timeout       = 30

  environment {
    variables = {
      MODEL_FUNCTION_NAME = local.model_function
      MODEL_ALIAS         = local.alias_name
      REGISTRY_TABLE      = local.registry_table
      MODEL_ID            = local.model_id
    }
  }

  depends_on = [aws_cloudwatch_log_group.function]
}
