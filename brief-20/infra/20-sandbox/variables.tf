variable "package_keys" {
  description = "Object keys of the two zips in the registry bucket, built by brief-20/tools/build_package.sh"
  type        = map(string)
  validation {
    condition = toset(keys(var.package_keys)) == toset(["analyst", "sandbox"]) && alltrue([
      for key in values(var.package_keys) : can(regex("^packages/20-sandbox/[0-9a-f]{64}\\.zip$", key))
    ])
    error_message = "package_keys has analyst and sandbox, each packages/20-sandbox/<64 hex>.zip."
  }
}

variable "log_retention_days" {
  description = "Retention of the two log groups"
  type        = number
  default     = 30
  validation {
    condition     = contains([1, 3, 5, 7, 14, 30, 60, 90], var.log_retention_days)
    error_message = "Use a retention that CloudWatch accepts, at most 90 days."
  }
}
