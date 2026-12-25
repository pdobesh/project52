output "role_arns" {
  description = "ARN of every role in this module."
  value       = { for name, role in aws_iam_role.this : name => role.arn }
}

# Everything that decides what a role may do. tests/roles.tftest.hcl compares both outputs with tests/golden/.
output "role_documents" {
  description = "Path, session length, trust policy, inline policy and names of the managed policies of every role."
  value = {
    for name, role in aws_iam_role.this : name => {
      path                 = role.path
      max_session_duration = role.max_session_duration
      trust_policy         = jsondecode(role.assume_role_policy)
      inline_policies      = { (aws_iam_role_policy.this[name].name) = jsondecode(aws_iam_role_policy.this[name].policy) }
      exclusive_inline     = aws_iam_role_policies_exclusive.this[name].policy_names
      managed_policies     = local.attached[name]
    }
  }
}

output "managed_documents" {
  description = "The managed policies: the parts of the briefs, and the one policy with iam:PassRole."
  value = {
    for name, policy in aws_iam_policy.this : name => {
      path        = policy.path
      attached_to = sort([for role, names in local.attached : role if contains(names, name)])
      policy      = jsondecode(policy.policy)
    }
  }
}
