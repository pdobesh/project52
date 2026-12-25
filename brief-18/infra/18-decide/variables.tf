# brief-16/ops/packages.py builds the zips with brief-18/tools/build_package.sh and passes their keys. A key follows
# from the content of its zip, so new code always means a new key and Terraform sees the change.
variable "package_keys" {
  description = "Function name => object key of its zip in the bucket rl-ds-registry"
  type        = map(string)

  validation {
    condition     = toset(keys(var.package_keys)) == toset(["rl-ds-audit", "rl-ds-decide"])
    error_message = "Give one key for rl-ds-audit and one for rl-ds-decide."
  }
  validation {
    condition = alltrue([
      for key in values(var.package_keys) : can(regex("^packages/18-decide/[0-9a-f]{64}\\.zip$", key))
    ])
    error_message = "A key has the form packages/18-decide/<sha256>.zip."
  }
}
