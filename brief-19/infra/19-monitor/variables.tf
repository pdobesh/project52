variable "package_sha256" {
  description = "SHA-256 of the zip that terraform.yml uploaded to packages/19-monitor/"
  type        = string
  validation {
    condition     = can(regex("^[0-9a-f]{64}$", var.package_sha256))
    error_message = "package_sha256 is 64 lower-case hexadecimal characters."
  }
}

variable "plan_sha256" {
  description = "SHA-256 of the analysis plan, copied into every result"
  type        = string
  validation {
    condition     = can(regex("^[0-9a-f]{64}$", var.plan_sha256))
    error_message = "plan_sha256 is 64 lower-case hexadecimal characters."
  }
}

variable "input_prefix" {
  description = "Prefix of the runs bucket that the monitor reads"
  type        = string
  default     = "drill/"
  validation {
    # inference-log/ is SHOULD and needs a wider role first.
    condition     = var.input_prefix == "drill/"
    error_message = "Only drill/ is allowed."
  }
}
