# Credentials come from the environment, never from this file.
provider "aws" {
  region = local.region
  default_tags {
    tags = local.tags
  }
}
