# Teardown of the bootstrap

Only the owner does this, and it comes last: after every stack, `16-base` included. The order of the stacks is in
`brief-16/ops/README.md`.

1. Every stack is gone. The network interfaces of the function of Brief 20 are gone too: Lambda deletes them with the
   role `rl-ds-fn-sandbox`, and that can take 20 minutes. Without the role they stay.
2. No workflow run is in progress. After this step none can assume a role.
3. The owner's identity (`tf-admin`) does the work. `rl-ds-operator` and `rl-ds-ci-apply` cannot: both deny every change
   in IAM and the state of this module.
4. `prevent_destroy` is not used here, so read the plan before the answer `yes`. It destroys only these kinds of
   resources: `aws_iam_role`, `aws_iam_role_policy`, `aws_iam_policy`, `aws_iam_role_policies_exclusive` and
   `aws_iam_role_policy_attachments_exclusive`. All of them are under `/rl/ds/`.
5. The OIDC provider `token.actions.githubusercontent.com` stays. It is a data source here; `projekt41` owns it.
6. Left over, outside this state: the state object `project52/brief-16/bootstrap/terraform.tfstate` with its versions, the
   saved plans below `project52/plans/`, the GitHub environments and the secret `ACCOUNT_ID`, and the profile
   `rl-ds-operator` of the owner. The owner decides about each.

Check afterwards, with the read-only profile, that both lists are empty:

```bash
cd /mnt/c/pokusy/project52
WSLENV=AWS_PROFILE AWS_PROFILE=default aws.exe iam list-roles --path-prefix /rl/ds/ --query 'Roles[].RoleName'
WSLENV=AWS_PROFILE AWS_PROFILE=default aws.exe iam list-policies --scope Local --path-prefix /rl/ds/ --query 'Policies[].PolicyName'
```
