# The bucket name holds the account ID, so the values come from the gitignored backend.hcl or from
# terraform.yml. Tests run with init -backend=false and never touch state.
terraform {
  backend "s3" {}
}
