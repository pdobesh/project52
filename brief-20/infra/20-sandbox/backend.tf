# The bucket name holds the account ID, so the values come from the gitignored backend.hcl or from
# brief-16/ops/stack.sh. Tests run with init -backend=false and never touch state.
terraform {
  backend "s3" {}
}
