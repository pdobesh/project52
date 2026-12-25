# Runs with a mocked provider: no AWS credentials, no call to AWS.
#
# Every role and every managed policy equals its golden file, so a change of a right is visible in the review as the
# whole rendered policy, also when another brief makes it. What must never be in a golden file is checked by rules.py
# (tests/test_bootstrap_rules.py). To write the golden files: python -m bootstrap.golden --write, from brief-16/.
#
# The folders in tests/planted/ stand in for what another brief hands in.

mock_provider "aws" {
  mock_data "aws_caller_identity" {
    defaults = { account_id = "<ACCT>" }
  }
  mock_data "aws_iam_openid_connect_provider" {
    defaults = { arn = "arn:aws:iam::<ACCT>:oidc-provider/token.actions.githubusercontent.com" }
  }
}

variables {
  owner_operator_arns = ["arn:aws:iam::<ACCT>:user/owner"]
}

run "golden_files" {
  command = plan

  assert {
    condition = (
      toset(keys(output.role_documents)) == toset([for f in fileset("tests/golden", "*.json") : trimsuffix(f, ".json")])
      && toset(keys(output.managed_documents)) == toset([for f in fileset("tests/golden/managed", "*.json") : trimsuffix(f, ".json")])
    )
    error_message = "Every role and every managed policy has exactly one golden file."
  }

  assert {
    condition = alltrue([
      for name, doc in output.role_documents :
      jsonencode(doc) == jsonencode(try(jsondecode(file("tests/golden/${name}.json")), null))
    ])
    error_message = "Rendered roles: ${jsonencode({ for name, doc in output.role_documents : name => doc if jsonencode(doc) != jsonencode(try(jsondecode(file("tests/golden/${name}.json")), null)) })}"
  }

  assert {
    condition = alltrue([
      for name, doc in output.managed_documents :
      jsonencode(doc) == jsonencode(try(jsondecode(file("tests/golden/managed/${name}.json")), null))
    ])
    error_message = "Rendered managed policies: ${jsonencode({ for name, doc in output.managed_documents : name => doc if jsonencode(doc) != jsonencode(try(jsondecode(file("tests/golden/managed/${name}.json")), null)) })}"
  }
}

run "sessions_and_pass_role" {
  command = plan

  assert {
    condition     = { for name, role in aws_iam_role.this : name => role.max_session_duration if role.max_session_duration != 3600 } == { "rl-ds-ci-eval" = 21600 }
    error_message = "Only rl-ds-ci-eval has a session longer than one hour."
  }

  assert {
    condition     = [for name, names in local.attached : name if contains(names, "rl-ds-pass-role")] == ["rl-ds-ci-apply", "rl-ds-operator"]
    error_message = "The policy with iam:PassRole is attached to two roles only."
  }
}

run "attachments_are_exclusive" {
  # With the mocked provider this creates nothing; the ARNs of the policies are known only after an apply.
  command = apply

  assert {
    condition = alltrue([
      for name, doc in output.role_documents :
      jsonencode(sort(aws_iam_role_policy_attachments_exclusive.this[name].policy_arns)) == jsonencode(sort([for key in doc.managed_policies : aws_iam_policy.this[key].arn]))
      && jsonencode(doc.exclusive_inline) == jsonencode([name])
    ])
    error_message = "A role has its one inline policy and the managed policies of its golden file, nothing else."
  }
}

# The positive twin of the refusals below: a role and a part that keep the rules.
run "accepts_a_role_and_a_part" {
  command = plan
  variables {
    briefs_folder = "tests/planted/good"
  }

  assert {
    condition = (
      contains(keys(aws_iam_role.this), "rl-ds-fn-model")
      && contains(local.attached["rl-ds-ci-plan"], "rl-ds-ci-plan-brief-17")
      && length(local.attached["rl-ds-fn-model"]) == 0
    )
    error_message = "The role is created without managed policies, the part is a managed policy of rl-ds-ci-plan."
  }
}

run "refuses_a_deny_in_a_part" {
  command = plan
  variables {
    briefs_folder = "tests/planted/deny"
  }
  expect_failures = [aws_iam_policy.this]
}

run "refuses_pass_role_in_a_part" {
  command = plan
  variables {
    briefs_folder = "tests/planted/pass-role"
  }
  expect_failures = [aws_iam_policy.this]
}

run "refuses_a_name_pattern_in_a_part" {
  command = plan
  variables {
    briefs_folder = "tests/planted/pattern"
  }
  expect_failures = [aws_iam_policy.this]
}

run "refuses_a_part_that_is_too_long" {
  command = plan
  variables {
    briefs_folder = "tests/planted/too-long"
  }
  expect_failures = [aws_iam_policy.this]
}

run "refuses_a_part_for_a_role_of_another_brief" {
  command = plan
  variables {
    briefs_folder = "tests/planted/foreign-role"
  }
  expect_failures = [aws_iam_policy.this]
}

run "refuses_a_trust_form_it_does_not_know" {
  command = plan
  variables {
    briefs_folder = "tests/planted/trust"
  }
  expect_failures = [aws_iam_role.this]
}

run "refuses_the_account_root" {
  command = plan
  variables {
    owner_operator_arns = ["arn:aws:iam::<ACCT>:root"]
  }
  expect_failures = [var.owner_operator_arns]
}

run "refuses_a_wildcard_operator" {
  command = plan
  variables {
    owner_operator_arns = ["arn:aws:iam::<ACCT>:user/*"]
  }
  expect_failures = [var.owner_operator_arns]
}

run "refuses_no_operator" {
  command = plan
  variables {
    owner_operator_arns = []
  }
  expect_failures = [var.owner_operator_arns]
}

run "refuses_another_account" {
  command = plan
  variables {
    owner_operator_arns = ["arn:aws:iam::<OTHER>:user/owner"]
  }
  expect_failures = [var.owner_operator_arns]
}

run "refuses_the_identity_of_claude" {
  command = plan
  variables {
    owner_operator_arns = ["arn:aws:iam::<ACCT>:user/claude-ro"]
  }
  expect_failures = [var.owner_operator_arns]
}

run "refuses_another_folder" {
  command = plan
  variables {
    briefs_folder = "../../../elsewhere"
  }
  expect_failures = [var.briefs_folder]
}
