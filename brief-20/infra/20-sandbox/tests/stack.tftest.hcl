# No AWS: the provider is mocked. The account is "aws": the provider accepts it in an ARN, and no real
# account number is written down.
mock_provider "aws" {
  override_data {
    target = data.aws_caller_identity.current
    values = { account_id = "aws" }
  }
  override_data {
    target = data.aws_partition.current
    values = { partition = "aws" }
  }
}

variables {
  package_keys = {
    sandbox = "packages/20-sandbox/1111111111111111111111111111111111111111111111111111111111111111.zip"
    analyst = "packages/20-sandbox/2222222222222222222222222222222222222222222222222222222222222222.zip"
  }
}

run "network_is_closed" {
  command = plan

  assert {
    condition = (
      aws_vpc.sandbox.cidr_block == "10.52.0.0/24" &&
      aws_vpc.sandbox.enable_dns_support == false &&
      aws_vpc.sandbox.enable_dns_hostnames == false &&
      aws_subnet.sandbox.cidr_block == "10.52.0.0/26" &&
      aws_subnet.sandbox.map_public_ip_on_launch == false
    )
    error_message = "The VPC has one small subnet, no DNS and no public address."
  }
  assert {
    condition     = length(aws_security_group.sandbox.ingress) == 0 && length(aws_security_group.sandbox.egress) == 0
    error_message = "The security group has no rule in either direction."
  }
}

# A plan cannot show that something is absent, so the sources of the stack are searched.
run "no_way_out_in_the_sources" {
  command = plan

  assert {
    condition = aws_vpc.sandbox.cidr_block != "" && alltrue([for name in fileset(".", "*.tf") : length(regexall(
      "aws_internet_gateway|aws_nat_gateway|aws_egress_only|aws_vpc_endpoint|aws_route|aws_default_|_rule\"|aws_eip|aws_vpc_peering|aws_ec2_transit|aws_vpn|aws_lambda_permission|aws_lambda_function_url|reserved_concurrent|aws_iam_",
      file(name))) == 0
    ])
    error_message = "No gateway, endpoint, route, rule, permission, function URL, reserved concurrency or IAM resource."
  }
}

run "functions" {
  command = plan

  assert {
    condition = (
      aws_lambda_function.sandbox.function_name == "rl-ds-sandbox" &&
      aws_lambda_function.sandbox.role == "arn:aws:iam::aws:role/rl/ds/rl-ds-fn-sandbox" &&
      aws_lambda_function.sandbox.runtime == "python3.12" &&
      aws_lambda_function.sandbox.architectures == tolist(["x86_64"]) &&
      aws_lambda_function.sandbox.memory_size == 2048 &&
      aws_lambda_function.sandbox.timeout == 60 &&
      aws_lambda_function.sandbox.handler == "b20_exec.lambda_sandbox.handler" &&
      length(aws_lambda_function.sandbox.vpc_config) == 1 &&
      length(aws_lambda_function.sandbox.environment) == 0 &&
      aws_lambda_function.sandbox.s3_bucket == "rl-ds-registry-aws-eu-north-1" &&
      aws_lambda_function.sandbox.s3_key == var.package_keys["sandbox"]
    )
    error_message = "The sandbox differs from the design."
  }
  assert {
    condition = (
      aws_lambda_function.analyst.function_name == "rl-ds-analyst" &&
      aws_lambda_function.analyst.role == "arn:aws:iam::aws:role/rl/ds/rl-ds-fn-analyst" &&
      aws_lambda_function.analyst.runtime == "python3.12" &&
      aws_lambda_function.analyst.memory_size == 512 &&
      aws_lambda_function.analyst.timeout == 90 &&
      aws_lambda_function.analyst.handler == "b20_exec.lambda_analyst.handler" &&
      length(aws_lambda_function.analyst.vpc_config) == 0 &&
      aws_lambda_function.analyst.s3_key == var.package_keys["analyst"]
    )
    error_message = "The analyst differs from the design."
  }
  assert {
    condition = aws_lambda_function.analyst.environment[0].variables == tomap({
      SWITCH_PARAM           = "/rl/ds/agent/enabled"
      SANDBOX_FUNCTION       = "rl-ds-sandbox"
      RUNS_BUCKET            = "rl-ds-runs-aws-eu-north-1"
      SANDBOX_PACKAGE_SHA256 = "1111111111111111111111111111111111111111111111111111111111111111"
    })
    error_message = "The analyst has four variables; the package hash is the one of the sandbox key."
  }
}

run "switch_logs_and_tags" {
  command = plan

  assert {
    condition = (
      aws_ssm_parameter.switch.name == "/rl/ds/agent/enabled" &&
      aws_ssm_parameter.switch.type == "String" &&
      aws_ssm_parameter.switch.value == "false"
    )
    error_message = "The switch starts as false."
  }
  assert {
    condition = length(aws_cloudwatch_log_group.function) == 2 && alltrue([
      for group in aws_cloudwatch_log_group.function : group.retention_in_days == 30
    ])
    error_message = "Both functions have a log group with 30 days."
  }
  # A mocked provider does not compute tags_all, so the input of default_tags is checked.
  assert {
    condition = tomap(local.tags) == tomap({
      Project   = "aws-reliability-lab"
      Repo      = "project52"
      ManagedBy = "20-sandbox"
    }) && strcontains(file("providers.tf"), "tags = local.tags")
    error_message = "Every resource gets the three tags that the policy parts ask for."
  }
}

run "a_short_hash_is_refused" {
  command = plan

  variables {
    package_keys = {
      sandbox = "packages/20-sandbox/11.zip"
      analyst = "packages/20-sandbox/2222222222222222222222222222222222222222222222222222222222222222.zip"
    }
  }
  # The local that reads the hash fails too; only the validation is expected.
  expect_failures = [var.package_keys]
}

run "a_third_package_is_refused" {
  command = plan

  variables {
    package_keys = {
      sandbox = "packages/20-sandbox/1111111111111111111111111111111111111111111111111111111111111111.zip"
      analyst = "packages/20-sandbox/2222222222222222222222222222222222222222222222222222222222222222.zip"
      other   = "packages/20-sandbox/3333333333333333333333333333333333333333333333333333333333333333.zip"
    }
  }
  expect_failures = [var.package_keys]
}
