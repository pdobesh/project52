# The Region is not a variable: the account's SCP allows eu-north-1 only (docs/lab-settings.md).

variable "owner_operator_arns" {
  description = "The owner's own identities. They may assume rl-ds-operator. Never claude-ro, the read-only identity of Claude."
  type        = list(string)

  validation {
    condition = length(var.owner_operator_arns) > 0 && alltrue([
      for arn in var.owner_operator_arns :
      startswith(arn, "arn:aws:iam::${local.account_id}:") && can(regex("^arn:aws:iam::[^:]+:(user|role)/[A-Za-z0-9+=,.@_/-]+$", arn))
    ])
    error_message = "At least one ARN of an IAM user or role of this account. No account root, no wildcard."
  }

  validation {
    condition     = alltrue([for arn in var.owner_operator_arns : !strcontains(lower(arn), "claude")])
    error_message = "Claude works under claude-ro, so that identity must not be an operator."
  }
}

variable "briefs_folder" {
  description = "Where the folders brief-17 to brief-20 are, relative to this module. Only the tests use another folder."
  type        = string
  default     = "../.."

  validation {
    condition     = var.briefs_folder == "../.." || startswith(var.briefs_folder, "tests/planted/")
    error_message = "Only the repository root, or a folder of the tests."
  }
}
