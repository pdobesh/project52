terraform {
  required_version = "~> 1.17"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = ">= 6.75.0, < 7.0.0"
    }
  }

  # The bucket name holds the account ID, so the values come from the gitignored backend.hcl or from
  # brief-16/ops/stack.sh. Tests run with init -backend=false and never touch state.
  backend "s3" {}
}

# Credentials come from the environment, never from this file.
provider "aws" {
  region = local.region
  default_tags {
    tags = local.tags
  }
}
