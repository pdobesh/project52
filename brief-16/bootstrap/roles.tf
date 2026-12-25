# Every IAM role under /rl/ds/, applied by the owner. The format is in policies/README.md.
#
#   brief-NN/bootstrap/roles.yaml                            the roles of a brief and who may assume them
#   brief-NN/bootstrap/policies/<role>.json.tftpl            the inline policy of such a role
#   brief-NN/bootstrap/policies/<role>.brief-NN.json.tftpl   a part: what a brief adds to a role of Brief 16
#
# Every part becomes a managed policy of its own. The exclusive resources remove whatever was added outside
# Terraform. rules.py checks the golden files for what must never be in here.

data "aws_caller_identity" "current" {}

# projekt41 owns the provider. It is read here, never managed.
data "aws_iam_openid_connect_provider" "github" {
  url = "https://${local.oidc_host}"
}

locals {
  partition  = "aws"
  region     = "eu-north-1"
  account_id = data.aws_caller_identity.current.account_id
  path       = "/rl/ds/"

  oidc_host = "token.actions.githubusercontent.com"
  # The numeric IDs do not change when the owner or the repository is renamed.
  github_sub = "repo:pdobesh@354404008/project52@1509984513:"
  workflows  = "pdobesh/project52/.github/workflows"
  main       = "refs/heads/main"

  template_vars = {
    partition       = local.partition
    region          = local.region
    account_id      = local.account_id
    registry_bucket = "rl-ds-registry-${local.account_id}-${local.region}"
    runs_bucket     = "rl-ds-runs-${local.account_id}-${local.region}"
    holdout_bucket  = "rl-ds-holdout-${local.account_id}-${local.region}"
    state_bucket    = "tfstate-${local.account_id}-${local.region}"
  }

  # --- what the briefs hand in --------------------------------------------------------------------

  folders = merge(
    { "16" = path.module },
    { for brief in ["17", "18", "19", "20"] : brief => "${path.module}/${var.briefs_folder}/brief-${brief}/bootstrap" },
  )

  # A brief that has not handed in anything has no folder yet.
  role_files = {
    for brief, folder in local.folders : brief => yamldecode(file("${folder}/roles.yaml")) if fileexists("${folder}/roles.yaml")
  }

  roles = merge([
    for brief, content in local.role_files : {
      for name, role in content.roles : name => {
        brief       = brief
        description = role.description
        template    = "${local.folders[brief]}/policies/${name}.json.tftpl"
        trust       = flatten([role.trust]) # one entry or a list of entries
      }
    }
  ]...)

  parts = merge([
    for brief, folder in local.folders : {
      for name in fileset(folder, "policies/*.brief-${brief}.json.tftpl") :
      "${trimsuffix(basename(name), ".brief-${brief}.json.tftpl")}-brief-${brief}" => {
        role       = trimsuffix(basename(name), ".brief-${brief}.json.tftpl")
        brief      = brief
        statements = jsondecode(templatefile("${folder}/${name}", local.template_vars)).Statement
      }
    }
  ]...)

  # --- the one iam:PassRole statement ---------------------------------------------------------------

  pass_role_policy = "rl-ds-pass-role"
  may_pass_role    = ["rl-ds-ci-apply", "rl-ds-operator"]
  pass_role_statements = [{
    Sid       = "PassFunctionRolesToLambda"
    Effect    = "Allow"
    Action    = "iam:PassRole"
    Resource  = "arn:${local.partition}:iam::${local.account_id}:role${local.path}rl-ds-fn-*"
    Condition = { StringEquals = { "iam:PassedToService" = "lambda.amazonaws.com" } }
  }]

  managed = merge(
    {
      for key, part in local.parts : key => {
        description = "Brief ${part.brief}: what it needs in ${part.role}. Allow only; the Deny statements are in the role."
        policy      = jsonencode({ Version = "2012-10-17", Statement = part.statements })
      }
    },
    {
      (local.pass_role_policy) = {
        description = "Brief 16: the only iam:PassRole, for roles rl-ds-fn-* and Lambda."
        policy      = jsonencode({ Version = "2012-10-17", Statement = local.pass_role_statements })
      }
    },
  )

  attached = {
    for name in keys(local.roles) : name => sort(concat(
      [for key, part in local.parts : key if part.role == name],
      contains(local.may_pass_role, name) ? [local.pass_role_policy] : [],
    ))
  }

  # --- trust policies -------------------------------------------------------------------------------

  # Only the forms listed here give a statement; anything else fails the precondition of the role.
  trust_statements = {
    for name, role in local.roles : name => concat(
      [
        for t in role.trust : {
          Sid       = "OwnerOperatorIdentities"
          Effect    = "Allow"
          Principal = { AWS = var.owner_operator_arns }
          Action    = "sts:AssumeRole"
        } if try(t.identities, "") == "owner_operator" && name == "rl-ds-operator"
      ],
      [
        for t in role.trust : {
          Sid       = "LambdaService"
          Effect    = "Allow"
          Principal = { Service = "lambda.amazonaws.com" }
          Action    = "sts:AssumeRole"
        } if try(t.service, "") == "lambda.amazonaws.com" && startswith(name, "rl-ds-fn-")
      ],
      [
        # A pull request runs its own copy of the workflow file, so only the name of the workflow can be pinned.
        for g in local.github[name] : {
          Sid       = "GitHubPullRequest"
          Effect    = "Allow"
          Principal = { Federated = data.aws_iam_openid_connect_provider.github.arn }
          Action    = "sts:AssumeRoleWithWebIdentity"
          Condition = { StringEquals = {
            "${local.oidc_host}:aud"      = "sts.amazonaws.com"
            "${local.oidc_host}:sub"      = "${local.github_sub}pull_request"
            "${local.oidc_host}:workflow" = g.workflow
          } }
        } if jsonencode(sort(keys(g))) == jsonencode(["event", "workflow"]) && try(g.event, "") == "pull_request"
      ],
      [
        for g in local.github[name] : {
          Sid       = "GitHubMain"
          Effect    = "Allow"
          Principal = { Federated = data.aws_iam_openid_connect_provider.github.arn }
          Action    = "sts:AssumeRoleWithWebIdentity"
          Condition = { StringEquals = {
            "${local.oidc_host}:aud"              = "sts.amazonaws.com"
            "${local.oidc_host}:sub"              = "${local.github_sub}ref:${local.main}"
            "${local.oidc_host}:job_workflow_ref" = "${local.workflows}/${g.workflow_file}@${local.main}"
          } }
        } if jsonencode(sort(keys(g))) == jsonencode(["ref", "workflow_file"]) && try(g.ref, "") == local.main
      ],
      [
        for g in local.github[name] : {
          Sid       = "GitHubEnvironment"
          Effect    = "Allow"
          Principal = { Federated = data.aws_iam_openid_connect_provider.github.arn }
          Action    = "sts:AssumeRoleWithWebIdentity"
          Condition = { StringEquals = {
            "${local.oidc_host}:aud"              = "sts.amazonaws.com"
            "${local.oidc_host}:sub"              = "${local.github_sub}environment:${g.environment}"
            "${local.oidc_host}:job_workflow_ref" = "${local.workflows}/${g.workflow_file}@${local.main}"
            "${local.oidc_host}:ref"              = local.main
          } }
        } if jsonencode(sort(keys(g))) == jsonencode(["environment", "workflow_file"])
      ],
    )
  }

  github = {
    for name, role in local.roles : name => [for t in role.trust : t.github if can(t.github) && startswith(name, "rl-ds-ci-")]
  }
}

resource "aws_iam_role" "this" {
  for_each = local.roles

  name        = each.key
  path        = local.path
  description = each.value.description
  # A job of the queue runs up to 300 minutes. Every other role keeps one hour (docs/lab-settings.md).
  max_session_duration = each.key == "rl-ds-ci-eval" ? 21600 : 3600
  assume_role_policy   = jsonencode({ Version = "2012-10-17", Statement = local.trust_statements[each.key] })

  lifecycle {
    precondition {
      condition     = can(regex("^rl-ds-(ci-[a-z]+|operator|fn-[a-z-]+)$", each.key))
      error_message = "${each.key}: a role is rl-ds-ci-<name>, rl-ds-fn-<name> or rl-ds-operator."
    }
    precondition {
      condition     = length(local.trust_statements[each.key]) == length(each.value.trust) && length(each.value.trust) > 0
      error_message = "${each.key}: an entry of `trust` has a form that is not allowed for this role (policies/README.md)."
    }
    precondition {
      condition     = sum([for content in local.role_files : length(content.roles)]) == length(local.roles)
      error_message = "Two briefs define a role with the same name."
    }
  }
}

resource "aws_iam_role_policy" "this" {
  for_each = local.roles

  name   = each.key
  role   = aws_iam_role.this[each.key].name
  policy = templatefile(each.value.template, local.template_vars)
}

resource "aws_iam_role_policies_exclusive" "this" {
  for_each = local.roles

  role_name    = aws_iam_role.this[each.key].name
  policy_names = [aws_iam_role_policy.this[each.key].name]
}

resource "aws_iam_policy" "this" {
  for_each = local.managed

  name        = each.key
  path        = local.path
  description = each.value.description
  policy      = each.value.policy

  lifecycle {
    # The main rules of rules.py, here too: a part must not get past an apply that skips the Python tool.
    precondition {
      condition = alltrue(flatten([
        for part in local.parts : [
          for s in part.statements :
          try(s.Effect, "") == "Allow" && can(s.Action) && can(s.Resource)
          && alltrue([for a in flatten([try(s.Action, "")]) : !can(regex("^(iam|sts):|[*?]", lower(a)))])
          && alltrue([for r in flatten([try(s.Resource, "")]) : !can(regex("rl-ds-[A-Za-z0-9_-]*[*?]", r))])
        ]
      ]))
      error_message = "A part (<role>.brief-NN.json.tftpl) holds Allow statements with Action and Resource, no IAM or STS action, no wildcard in an action and no rl-ds-*."
    }
    precondition {
      # The placeholder of the tests is shorter than an account ID, and jsonencode escapes it.
      condition     = length(replace(each.value.policy, "\\u003cACCT\\u003e", format("%012d", 0))) <= 6144
      error_message = "${each.key}: a managed policy has at most 6,144 characters."
    }
    precondition {
      condition     = alltrue([for part in local.parts : try(local.roles[part.role].brief, "") == "16"])
      error_message = "A part extends a role of Brief 16 only."
    }
  }
}

resource "aws_iam_role_policy_attachments_exclusive" "this" {
  for_each = local.roles

  role_name   = aws_iam_role.this[each.key].name
  policy_arns = [for name in local.attached[each.key] : aws_iam_policy.this[name].arn]

  # The Deny statements are in place before a managed policy is attached.
  depends_on = [aws_iam_role_policies_exclusive.this]
}
